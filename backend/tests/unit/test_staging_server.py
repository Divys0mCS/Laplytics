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
        logo=client.get("/assets/laplytics-logo.webp")
        assert logo.status_code==200 and logo.headers["content-type"]=="image/webp"
        assert logo.content[:4]==b"RIFF" and logo.content[8:12]==b"WEBP"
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
    """Use real loopback WebSockets, not concurrent TestClient exit stacks."""
    import asyncio
    from contextlib import AsyncExitStack
    import json
    import socket

    from uvicorn import Config,Server
    from websockets.asyncio.client import connect
    from websockets.exceptions import InvalidStatus

    async def run():
        source=dashboard_source(speed=0)
        config=StageConfig(source.manifest,SourceMode.FIXTURE)
        starts=[]
        keep_running=asyncio.Event()

        async def packets():
            starts.append(1)
            stream=demo_packets(dashboard_source(speed=0))
            try:
                yield await anext(stream)
                await keep_running.wait()
            finally:
                await stream.aclose()

        listener=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
        listener.bind(("127.0.0.1",0))
        port=listener.getsockname()[1]
        origin=f"http://127.0.0.1:{port}"
        base=f"ws://127.0.0.1:{port}/api/stage/ws?driver="
        app=create_stage_app(config,packets,port=port,interval=.1)
        server=Server(Config(app,log_level="error",proxy_headers=False))
        serving=asyncio.create_task(server.serve(sockets=[listener]))
        try:
            async with asyncio.timeout(10):
                while not server.started:
                    if serving.done():
                        serving.result()
                        raise RuntimeError("Stage failed to start")
                    await asyncio.sleep(.01)
                async with AsyncExitStack() as sockets:
                    viewers=[await sockets.enter_async_context(connect(base+str(driver),origin=origin))
                             for driver in (11,22,33,44)]
                    for viewer,driver in zip(viewers,(11,22,33,44)):
                        assert json.loads(await viewer.recv())["selected_driver"]==driver
                    with pytest.raises(InvalidStatus) as exc:
                        async with connect(base+"11",origin=origin):
                            pytest.fail("Fifth viewer should be rejected")
                    assert exc.value.response.status_code==403
                    await viewers[0].send(json.dumps({"command":"pause"}))
                    await viewers[0].wait_closed()
                    assert json.loads(await viewers[1].recv())["selected_driver"]==22
                    assert len(starts)==1
                    # Closed connection releases the slot; reconnect without
                    # restarting the producer or changing another viewer.
                    async with connect(base+"11",origin=origin) as rejoined:
                        assert json.loads(await rejoined.recv())["selected_driver"]==11
                    assert len(starts)==1
        finally:
            keep_running.set()
            server.should_exit=True
            try:
                await asyncio.wait_for(serving,5)
            finally:
                listener.close()
    asyncio.run(run())
