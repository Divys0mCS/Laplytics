"""Provider integration tests: no actual external connections or credentials."""
import asyncio
from datetime import datetime,timedelta,timezone
import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.live.access import LiveAccessPolicy,SourceMode
from app.live.discovery import discover_session
from app.live.ingestion import RawEvent
from app.live.signalr_adapter import SignalREnvelope
from app.live.signalr_fixture import fixture_envelope
from app.live.staging.config import StageConfig,OPENF1_SOURCE
from app.live.staging.lifecycle import run_stage
from app.live.staging.normalize import NormalizedFrame,normalized_frame
from app.live.staging.providers import (IngestionMode,ingestion_mode,PacketProvider,
    OpenF1Provider,AuthorizedSignalRProvider,BufferedProvider)
from app.live.staging.server import create_stage_app
from app.live.staging.state import StageState
from app.live.staging.transport import Packet,TOPICS,HOST,WEBSOCKET_PORT,TransportInterrupted,TransportRejected
from scripts import run_ingestion_stage


def configuration(mode=SourceMode.FIXTURE):
    now=datetime.now(timezone.utc)
    source="fixture:provider-contract" if mode==SourceMode.FIXTURE else OPENF1_SOURCE
    manifest=discover_session(source,[dict(session_key=42,meeting_key=7,session_name="Fictional test",
        date_start=(now-timedelta(minutes=1)).isoformat(),date_end=(now+timedelta(minutes=10)).isoformat())],
        [dict(session_key=42,driver_number=11,full_name="Example driver")],session_key=42)
    return StageConfig(manifest,mode,LiveAccessPolicy(True,"fictional test only"),"fake-token" if mode==SourceMode.PROVIDER else "")


def packet(config, topic="car_data", **changes):
    now=datetime.now(timezone.utc)
    fields=dict(speed=123,throttle=0,brake=0,n_gear=4,rpm=8000) if topic=="car_data" else dict(x=10,y=20,z=0)
    row=dict(session_key=42,meeting_key=7,driver_number=11,date=now.isoformat())|fields|changes
    return Packet("v1/"+topic,json.dumps(row).encode(),now)


def envelope(config,topic="car_data"):
    p=packet(config,topic)
    return fixture_envelope(RawEvent(topic,json.loads(p.payload)),received_at=p.received_at)


class FakeWssClient:
    def __init__(self,c,*,reject=False):
        self.config=c;self.reject=reject;self.closed=False;self.tls=False
    def username_pw_set(self,username,password):
        assert username and password=="fake-token"
    def tls_set(self):self.tls=True
    def connect_async(self,host,port,keepalive):
        assert (host,port,keepalive)==(HOST,WEBSOCKET_PORT,30)
    def subscribe(self,topics):
        assert topics==[(t,0) for t in TOPICS]
        return 0,7
    def loop_start(self):
        reason=SimpleNamespace(is_failure=self.reject)
        self.on_connect(self,None,None,reason,None)
        if self.reject:return
        self.on_subscribe(self,None,7,[reason]*len(TOPICS),None)
        p=packet(self.config)
        self.on_message(self,None,SimpleNamespace(topic=p.topic,payload=p.payload,retain=False))
    def disconnect(self):pass
    def loop_stop(self):self.closed=True


def test_mode_and_real_signalr_gate():
    assert ingestion_mode({})==IngestionMode.REPLAY
    assert ingestion_mode({"INGESTION_MODE":"openf1"})==IngestionMode.OPENF1
    with pytest.raises(ValueError):ingestion_mode({"INGESTION_MODE":"live"})
    with pytest.raises(ValueError,match="not authorized"):
        AuthorizedSignalRProvider(configuration(SourceMode.PROVIDER),lambda:None)
    with pytest.raises(ValueError):
        OpenF1Provider(configuration())


def test_openf1_wss_mock_normalized_and_token_not_reported():
    c=configuration(SourceMode.PROVIDER);client=FakeWssClient(c)
    async def run():
        provider=OpenF1Provider(c,client_factory=lambda:client)
        stream=provider.frames()
        frame=await anext(stream)
        assert isinstance(frame,NormalizedFrame) and frame.value.channels.speed_kph==123
        assert frame.value.channels.throttle_pct==0 and frame.value.channels.brake_active is False
        assert frame.value.source==OPENF1_SOURCE and frame.value.session_key==42
        await stream.aclose()
        assert "fake-token" not in str(provider.transport.metrics.summary())
    asyncio.run(run())
    assert client.tls and client.closed


def test_openf1_authentication_rejection_is_not_retried():
    c=configuration(SourceMode.PROVIDER);client=FakeWssClient(c,reject=True)
    provider=BufferedProvider(OpenF1Provider(c,client_factory=lambda:client))
    state=StageState(c)
    asyncio.run(run_stage(c,provider.frames,state.consume,state.clear_current,state.report,max_seconds=2))
    assert state.report.stop_reason=="transport_rejected" and state.report.retries==0
    assert client.closed


def test_signalr_car_position_invalid_and_scope_uses_existing_state():
    c=configuration()
    async def messages():
        yield envelope(c)
        yield envelope(c,"location")
        yield SignalREnvelope("CarData.z","not base64",datetime.now(timezone.utc))
    provider=BufferedProvider(AuthorizedSignalRProvider(c,messages))
    state=StageState(c)
    asyncio.run(run_stage(c,provider.frames,state.consume,state.clear_current,state.report,max_seconds=2))
    assert state.report.received==3 and state.accepted==2 and state.report.invalid==1
    assert state.report.status=="completed"
    snapshot=state.snapshot(11)
    assert snapshot["trace"][0]["channels"]["speed_kph"]==123
    assert snapshot["drivers"][0]["location"]["channels"]["x"]==10
    assert snapshot["drivers"][0]["position"] is None
    assert snapshot["drivers"][0]["last_reported_lap"] is None
    assert provider.diagnostics()["enqueued"]==provider.diagnostics()["delivered"]==3


def test_idle_retry_backoff_and_state_clearing():
    c=configuration();tries=[];delays=[]
    async def messages():
        tries.append(1)
        yield packet(c)
        await asyncio.sleep(10)
    provider=BufferedProvider(PacketProvider(c,messages),idle_timeout=.01)
    state=StageState(c)
    async def delay(seconds):
        delays.append(seconds)
        assert not state.latest
    asyncio.run(run_stage(c,provider.frames,state.consume,state.clear_current,state.report,max_retries=2,
                          max_seconds=2,sleep=delay))
    assert delays==[1,2] and len(tries)==3
    assert state.report.gap_count==3 and state.report.stop_reason=="retry_budget_exhausted"
    assert state.report.status=="failed" and not state.latest
    assert provider.diagnostics()["idle_timeouts"]==3


def test_buffer_overflow_abandons_pending_records_and_cleans_up():
    c=configuration()
    async def go():
        gate=asyncio.Event()
        async def packets():
            yield packet(c)
            await gate.wait()
            for _ in range(50):yield packet(c)
        provider=BufferedProvider(PacketProvider(c,packets),capacity=1)
        stream=provider.frames()
        await anext(stream)
        gate.set()
        await asyncio.sleep(.03)
        with pytest.raises(TransportInterrupted):await anext(stream)
        m=provider.diagnostics()
        assert m["overflow"]==1 and m["high_water"]==1
        assert m["enqueued"]==m["delivered"]+m["discarded"]
    asyncio.run(go())


def test_adapter_websocket_snapshot_and_private_diagnostics():
    c=configuration()
    async def messages():
        yield envelope(c)
        yield envelope(c,"location")
        await asyncio.sleep(.1)
    provider=BufferedProvider(AuthorizedSignalRProvider(c,messages))
    app=create_stage_app(c,provider.frames,interval=.1,ingestion_diagnostics=provider.diagnostics)
    base="http://127.0.0.1:8765"
    with TestClient(app,base_url=base,client=("127.0.0.1",40000)) as client:
        with client.websocket_connect("ws://127.0.0.1:8765/api/stage/ws?driver=11",headers={"origin":base}) as ws:
            for _ in range(10):
                frame=ws.receive_json()
                if frame["status"]=="completed":break
            assert frame["status"]=="completed" and frame["mode"]=="fixture"
            assert frame["diagnostics"]["accepted"]==2
            assert frame["diagnostics"]["ingestion"]["delivered"]==2
            assert frame["trace"][-1]["channels"]["speed_kph"]==123
        assert client.get("/api/stage/ready").status_code==503


def test_flag_routes_without_network(monkeypatch):
    called=[]
    monkeypatch.setattr(run_ingestion_stage.run_live_stage,"main",lambda args:called.append(args))
    monkeypatch.delenv("INGESTION_MODE",raising=False)
    run_ingestion_stage.main(["--replay-speed","5"])
    assert called==[["--replay-speed","5","--mode","replay"]]
    monkeypatch.setenv("INGESTION_MODE","authorized_live")
    monkeypatch.setattr(run_ingestion_stage.uvicorn,"run",lambda app,**kw:called.append(kw))
    with pytest.raises(SystemExit):run_ingestion_stage.main([])
    run_ingestion_stage.main(["--fixture"])
    assert called[-1]["host"]=="127.0.0.1" and called[-1]["proxy_headers"] is False
    monkeypatch.setenv("INGESTION_MODE","openf1")
    with pytest.raises(SystemExit):run_ingestion_stage.main([])
    run_ingestion_stage.main(["--fixture"])
    assert called[-1]["host"]=="127.0.0.1"


def test_wss_client_constructor_uses_exact_path_and_transport(monkeypatch):
    import sys
    from types import ModuleType
    from app.live.staging.transport import make_websocket_client
    calls=[]
    class MockClient:
        def __init__(self,version,**kw):calls.append((version,kw))
        def ws_set_options(self,*,path):calls.append(path)
    paho=ModuleType("paho");paho.__path__=[]
    mqtt=ModuleType("paho.mqtt");mqtt.__path__=[]
    client=ModuleType("paho.mqtt.client")
    client.Client=MockClient;client.CallbackAPIVersion=SimpleNamespace(VERSION2=2)
    paho.mqtt=mqtt;mqtt.client=client
    for module in (paho,mqtt,client):monkeypatch.setitem(sys.modules,module.__name__,module)
    assert isinstance(make_websocket_client(),MockClient)
    assert calls==[(2,{"transport":"websockets","reconnect_on_failure":False}),"/mqtt"]


def test_frame_rejects_wrong_session_even_with_a_valid_observation():
    c=configuration()
    valid=normalized_frame(packet(c),c.manifest)
    assert valid.value is not None
    with pytest.raises(ValueError,match="identity"):
        NormalizedFrame(c.manifest,valid.value.model_copy(update={"session_key":999}))
    assert normalized_frame(packet(c,driver_number=22),c.manifest).value is None
