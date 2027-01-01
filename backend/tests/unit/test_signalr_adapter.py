"""Original fictional compressed frames; no network or provider records."""
import asyncio
from base64 import b64encode
from datetime import datetime, timedelta, timezone
import json
import zlib

from fastapi.testclient import TestClient
from pydantic import ValidationError
import pytest
from starlette.websockets import WebSocketDisconnect

from app.config.settings import Settings, settings, validate_runtime_settings
from app.live.access import SourceMode
from app.live.dashboard_fixture import dashboard_source
from app.live.discovery import discover_session
from app.live.normalization import normalize_record
from app.live.signalr_adapter import (
    MAX_DECOMPRESSED_BYTES, SignalRDecodeError, SignalREnvelope, decode_message,
)
from app.live.signalr_fixture import SignalRFixtureSource
from app.live.stream_runtime import FixtureRuntime
from app.main import app

START = datetime(2026, 1, 1, 10, tzinfo=timezone.utc)
RECEIPT = START + timedelta(seconds=10)
MANIFEST = discover_session("fixture:signalr-offline-test",
    [{"session_key": 9, "meeting_key": 9, "session_name": "Fictional",
      "date_start": START.isoformat(), "date_end": (START+timedelta(minutes=1)).isoformat()}],
    [{"session_key": 9, "driver_number": n, "full_name": f"Fixture {n}"} for n in (11, 22)],
    session_key=9)


def wire(document, *, raw=True):
    data = document if isinstance(document, bytes) else json.dumps(document, separators=(",", ":")).encode()
    compressor = zlib.compressobj(wbits=-zlib.MAX_WBITS if raw else zlib.MAX_WBITS)
    return b64encode(compressor.compress(data)+compressor.flush()).decode()


def car(channels=None, *, time=START, driver="11"):
    return {"Entries": [{"Utc": time.isoformat(), "Cars": {
        driver: {"Channels": channels if channels is not None else {"0": 7000, "2": 120, "3": 3, "4": 60, "5": 0, "45": 0}}}}]}


@pytest.mark.parametrize("raw",[True,False])
def test_car_mapping_and_receipt_time(raw):
    message=SignalREnvelope("CarData.z",wire(car(),raw=raw),RECEIPT)
    event,=decode_message(message,MANIFEST)
    observation=normalize_record(event,MANIFEST)
    assert observation.source==MANIFEST.session.source
    assert observation.received_at==RECEIPT and observation.observed_at==START
    assert observation.channels.model_dump()=={
        "kind":"car_data","speed_kph":120.0,"throttle_pct":60.0,
        "brake_active":False,"gear":3,"rpm":7000,"drs":0}


def test_multi_driver_position_and_missing_channel_mapping():
    document={"Position":[{"Timestamp":START.isoformat(),"Entries":{
        "11":{"X":-10,"Y":0},"22":{"X":0,"Y":5,"Z":0}}}]}
    events=decode_message(SignalREnvelope("Position.z",wire(document),RECEIPT),MANIFEST)
    assert len(events)==2
    a,b=[normalize_record(event,MANIFEST) for event in events]
    assert a.channels.x==-10 and a.channels.y==0 and a.channels.z is None
    assert b.channels.z==0 and b.channels.frame.endswith("-raw")
    event,=decode_message(SignalREnvelope("CarData.z",wire(car({"5":1,"4":0})),RECEIPT),MANIFEST)
    ob=normalize_record(event,MANIFEST)
    assert ob.channels.brake_active is True and ob.channels.throttle_pct==0
    assert ob.channels.speed_kph is None and ob.channels.rpm is None


@pytest.mark.parametrize("document",[
    car({"5":2}),car({"3":9}),car({"4":101}),car({"0":True}),car({"2":-1}),car({"unknown":0}),
    car(driver="99"),car(driver="011"),car(time=START-timedelta(seconds=1)),
    car(time=RECEIPT+timedelta(seconds=6)),{"Entries":[]},{"Entries":{}},
    {"Entries":[{"Utc":"not a timestamp","Cars":{}}]},
    {"Entries":[{"Utc":"2026-01-01T10:00:00","Cars":{"11":{"Channels":{"2":10}}}}]},
])
def test_reject_invalid_frame_before_emitting(document):
    with pytest.raises(SignalRDecodeError):
        decode_message(SignalREnvelope("CarData.z",wire(document),RECEIPT),MANIFEST)


def test_reject_whole_frame_for_invalid_second_observation():
    doc=car()
    doc["Entries"][0]["Cars"]["22"]={"Channels":{"2":-1}}
    with pytest.raises(SignalRDecodeError):
        decode_message(SignalREnvelope("CarData.z",wire(doc),RECEIPT),MANIFEST)


def test_reject_invalid_encoding_truncation_trailing_duplicate_keys_and_bomb():
    compressed=zlib.compress(json.dumps(car()).encode())
    for payload in ("not base64!", b64encode(compressed[:-1]).decode(),
                    b64encode(compressed+b"junk").decode(),
                    wire(b'{"Entries":[],"Entries":[]}'),
                    wire(b'{"Entries":[NaN]}'),
                    wire(b" "* (MAX_DECOMPRESSED_BYTES+1))):
        with pytest.raises(SignalRDecodeError):
            decode_message(SignalREnvelope("CarData.z",payload,RECEIPT),MANIFEST)
    with pytest.raises(SignalRDecodeError):
        decode_message(SignalREnvelope("TimingData",wire(car()),RECEIPT),MANIFEST)
    with pytest.raises(SignalRDecodeError):
        decode_message(SignalREnvelope("CarData.z",wire(car()),RECEIPT.replace(tzinfo=None)),MANIFEST)


def test_fixture_round_trip_keeps_existing_dashboard_sample_values_and_timing():
    async def run():
        origin=dashboard_source(speed=0)
        source=SignalRFixtureSource(origin)
        got=[r async for r in source.events()]
        assert len(got)==len(origin.records)==1308
        assert source.frames_decoded==1160 and source.timing_passthrough==148
        for original, decoded in zip(origin.records,got):
            a=normalize_record(original,origin.manifest)
            b=normalize_record(decoded,origin.manifest)
            assert a.record_id==b.record_id and a.channels==b.channels
            assert a.source==b.source and a.observed_at==b.observed_at
        origin.mode=SourceMode.REPLAY
        with pytest.raises(ValueError):
            SignalRFixtureSource(origin)
    asyncio.run(run())


def test_toggle_through_unchanged_websocket_route_and_broker(monkeypatch):
    monkeypatch.setattr(settings,"live_ingestion_source","signalr_fixture")
    monkeypatch.setattr(settings,"environment","test")
    monkeypatch.setattr(settings,"enable_live_fixture",True)
    monkeypatch.setattr(settings,"live_fixture_origins","http://localhost:8000")
    monkeypatch.setattr("app.api.routes.live_stream.FixtureRuntime",lambda:FixtureRuntime(speed=0))
    with TestClient(app) as client:
        with client.websocket_connect("/api/v1/live/sessions/1/ws",headers={"origin":"http://localhost:8000"}) as ws:
            received=[]
            with pytest.raises(WebSocketDisconnect) as e:
                while True:
                    received.append(ws.receive_json())
            assert e.value.code==1000
        assert received[0]["mode"]=="fixture"
        assert received[-1]["status"]=="completed"
        assert [f["cursor"]["sequence"] for f in received if f["type"]=="observation"]==list(range(1,7))
        runtime=app.state.live_runtime
        assert isinstance(runtime.source,SignalRFixtureSource)
        assert runtime.source.frames_decoded==7
        assert runtime.stats.inserted==6 and runtime.stats.duplicates==1
        assert runtime.stats.invalid==0
    monkeypatch.setattr(settings,"live_ingestion_source","fixture")
    assert not isinstance(FixtureRuntime(speed=0).source,SignalRFixtureSource)


def test_no_network_mode_and_production_rejects_opt_in():
    with pytest.raises(ValidationError):
        Settings(database_url="postgresql+pg8000://a:b@localhost/db",secret_key="example",
                 live_ingestion_source="signalr_live")
    with pytest.raises(ValueError, match="SignalR fixture"):
        validate_runtime_settings(Settings(database_url="postgresql+pg8000://a:b@localhost/db",
            secret_key="test-long-distinct-secret-123456789012",environment="production",
            live_ingestion_source="signalr_fixture"))
