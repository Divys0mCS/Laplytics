"""Real loopback WebSocket transport and concurrent client acceptance.

No database, external data, provider credentials, or licensed recording.
"""
import asyncio
import json
import socket
from datetime import datetime

import pytest

from uvicorn import Config, Server
from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosedOK

from app.config.settings import settings
from app.live.stream_runtime import FixtureRuntime
from app.main import app


@pytest.mark.parametrize("upstream", ["fixture", "signalr_fixture"])
def test_real_websocket_concurrent_clients_and_resume(monkeypatch, upstream):
    monkeypatch.setattr(settings, "live_ingestion_source", upstream)
    monkeypatch.setattr(settings, "enable_live_fixture", True)
    monkeypatch.setattr(settings, "environment", "test")
    monkeypatch.setattr(settings, "live_fixture_origins", "http://localhost:8000")
    monkeypatch.setattr("app.api.routes.live_stream.FixtureRuntime",
                        lambda: FixtureRuntime(speed=1, max_clients=32))

    async def scenario():
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        listener.bind(("127.0.0.1", 0))
        url = f"ws://127.0.0.1:{listener.getsockname()[1]}/api/v1/live/sessions/1/ws"
        server = Server(Config(app, log_level="error", ws_max_size=4096, ws_max_queue=1))
        serving = asyncio.create_task(server.serve(sockets=[listener]))
        async def collect(query=""):
            frames = []
            async with connect(url + query, origin="http://localhost:8000",
                               open_timeout=3, close_timeout=2) as ws:
                try:
                    while True:
                        frames.append(json.loads(await ws.recv()))
                except ConnectionClosedOK:
                    return frames
        try:
            async with asyncio.timeout(8):
                while not server.started:
                    if serving.done():
                        serving.result()
                        raise AssertionError("Server exited before startup")
                    await asyncio.sleep(0.01)
                results = await asyncio.gather(*(collect() for _ in range(16)))
                epoch = results[0][0]["cursor"]["epoch"]
                for frames in results:
                    assert frames[0]["type"] == "snapshot"
                    assert frames[-1]["status"] == "completed"
                    latest = {}
                    observations = frames[0]["observations"] + [
                        f for f in frames[1:] if f["type"] == "observation"]
                    for frame in observations:
                        assert frame["cursor"]["epoch"] == epoch
                        obs = frame["observation"]
                        key = (obs["driver_number"], obs["channels"]["kind"])
                        if key not in latest or datetime.fromisoformat(obs["observed_at"]) > datetime.fromisoformat(latest[key]["observed_at"]):
                            latest[key] = obs
                    assert len(latest) == 4
                    assert latest[(11, "car_data")]["channels"]["speed_kph"] == 136
                    assert latest[(22, "car_data")]["channels"]["speed_kph"] == 90
                runtime = app.state.live_runtime
                assert runtime.stats.received == 7 and runtime.stats.inserted == 6
                assert runtime.broker.peak_clients >= 2
                assert runtime.broker.client_count == 0
                resumed = await collect(f"?epoch={epoch}&after=3")
                assert [f["type"] for f in resumed] == [
                    "resume", "observation", "observation", "observation", "status"]
                assert [f["cursor"]["sequence"] for f in resumed[1:-1]] == [4, 5, 6]
                assert resumed[-1]["status"] == "completed"
                assert runtime.active_sockets == 0
        finally:
            server.should_exit = True
            try:
                await asyncio.wait_for(serving, 5)
            finally:
                listener.close()
    asyncio.run(scenario())


def test_broker_capacity_and_slow_client_under_sustained_load():
    from datetime import timedelta
    from app.live.stream_broker import Selection, StreamBroker, StreamCapacity
    from test_live_stream_state import setup_state

    async def scenario():
        state, events = setup_state(128)
        broker = StreamBroker(state, max_clients=32, queue_size=8)
        slow, _ = broker.subscribe(Selection())
        fast = [broker.subscribe(Selection())[0] for _ in range(31)]
        try:
            broker.subscribe(Selection())
        except StreamCapacity:
            pass
        else:
            raise AssertionError("Capacity limit bypassed")
        sample = events[0]
        for i in range(2048):
            broker.publish(sample.model_copy(update={
                "observed_at": sample.observed_at + timedelta(milliseconds=i)}))
            for sub in fast:
                assert (await sub.receive()).cursor.sequence == i + 1
        assert broker.overflows == 1 and await slow.receive() is None
        assert broker.client_count == 31 and len(state.history) == 128
        assert len(state._seen) == 128 and len(state.snapshot().observations) == 1
        broker.close()
        assert broker.client_count == 0
    asyncio.run(scenario())
