from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
import pytest

from app.live.access import SourceMode
from app.live.dashboard_fixture import dashboard_source
from app.live.staging.config import StageConfig
from app.live.staging.demo import demo_packets
from app.live.staging.server import create_stage_app

BASE="http://127.0.0.1:8765"


def test_local_stage_scope_and_demo_report():
    source=dashboard_source(speed=0)
    config=StageConfig(source.manifest,SourceMode.FIXTURE)
    app=create_stage_app(config,lambda:demo_packets(source),interval=.1)
    with TestClient(app,base_url=BASE,client=("127.0.0.1",40000)) as client:
        assert client.get("/").status_code==200
        assert client.get("/api/stage/manifest").headers["cache-control"]=="no-store"
        assert client.get("/api/stage/manifest",headers={"host":"evil.example"}).status_code==403
        assert client.get("/api/stage/manifest",headers={"origin":"https://evil.example"}).status_code==403
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect("ws://127.0.0.1:8765/api/stage/ws?driver=11",headers={"origin":"https://evil.example"}):
                pass
        with client.websocket_connect("ws://127.0.0.1:8765/api/stage/ws?driver=11&reference=22",headers={"origin":BASE}) as ws:
            for _ in range(30):
                data=ws.receive_json()
                if data["status"]=="completed":
                    break
            assert data["status"]=="completed" and data["mode"]=="fixture"
            assert data["drivers"][0]["last_reported_lap"]["duration_ms"]==18000
            assert len(data["trace"])<=240 and "research" not in data
            assert "token" not in str(data)
    remote_app=create_stage_app(config,lambda:demo_packets(dashboard_source(speed=0)),interval=.1)
    with TestClient(remote_app,base_url=BASE,client=("192.0.2.10",40000)) as client:
        assert client.get("/").status_code==403


def test_four_viewers_share_one_producer_and_reconnect_without_restarting():
    import asyncio
    from contextlib import ExitStack

    source=dashboard_source(speed=0)
    config=StageConfig(source.manifest,SourceMode.FIXTURE)
    starts=[]
    async def packets():
        starts.append(1)
        async for p in demo_packets(dashboard_source(speed=0)):
            yield p
            await asyncio.sleep(.001)
    app=create_stage_app(config,packets,interval=.1)
    with TestClient(app,base_url=BASE,client=("127.0.0.1",40000)) as client:
        with ExitStack() as sockets:
            viewers=[sockets.enter_context(client.websocket_connect(
                f"ws://127.0.0.1:8765/api/stage/ws?driver={driver}",headers={"origin":BASE}))
                for driver in (11,22,33,44)]
            for viewer,driver in zip(viewers,(11,22,33,44)):
                assert viewer.receive_json()["selected_driver"]==driver
            with pytest.raises(WebSocketDisconnect):
                with client.websocket_connect("ws://127.0.0.1:8765/api/stage/ws?driver=11",headers={"origin":BASE}):
                    pass
            viewers[0].send_json({"command":"pause"})
            # The private endpoint is read-only; application messages close only
            # that viewer and cannot affect the source or another viewer.
            frame=viewers[1].receive_json()
            assert frame["selected_driver"]==22
            assert len(starts)==1
        with client.websocket_connect("ws://127.0.0.1:8765/api/stage/ws?driver=11",headers={"origin":BASE}) as ws:
            assert ws.receive_json()["selected_driver"]==11
        assert len(starts)==1
