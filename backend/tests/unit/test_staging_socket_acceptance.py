"""Local real WebSocket acceptance with concurrent viewers and a source gap."""
import asyncio
from contextlib import AsyncExitStack
import json
import socket

import pytest
from uvicorn import Config, Server
from websockets.asyncio.client import connect
from websockets.exceptions import InvalidStatus

from app.live.staging.server import create_stage_app
from app.live.staging.soak_source import SoakSpec, SyntheticSoak


def test_real_stage_four_viewers_gap_reset_and_reconnect():
    async def scenario():
        source = SyntheticSoak(SoakSpec(seconds=4, drivers=4, hz=4, gaps=(2,), real_time=True))
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        origin = f"http://127.0.0.1:{port}"
        base = f"ws://127.0.0.1:{port}/api/stage/ws"
        app = create_stage_app(source.config, source.packets, port=port, interval=.1)
        server = Server(Config(app, log_level="error", proxy_headers=False, ws_max_size=1024, ws_max_queue=1))
        serving = asyncio.create_task(server.serve(sockets=[listener]))

        def viewer(number):
            return connect(f"{base}?driver={number}", origin=origin, open_timeout=2, close_timeout=1)

        async def collect(ws, number):
            saw_current = saw_gap = saw_recovered = False
            while True:
                row = json.loads(await ws.recv())
                assert row["selected_driver"] == number and len(row["drivers"]) == 4
                if row["status"] == "streaming" and row["analytics"]["current"]:
                    saw_current = True
                    if row["diagnostics"]["gap_count"]:
                        saw_recovered = True
                if row["status"] == "retrying":
                    assert row["trace"] == []
                    assert all(d["car"] is None and d["location"] is None for d in row["drivers"])
                    saw_gap = True
                if row["status"] == "completed":
                    assert row["diagnostics"]["attempts"] == 2
                    assert row["diagnostics"]["retries"] == row["diagnostics"]["gap_count"] == 1
                    assert row["diagnostics"]["stop_reason"] == "source_exhausted"
                    assert saw_current and saw_gap and saw_recovered
                    return row["diagnostics"]["received"]

        try:
            async with asyncio.timeout(15):
                while not server.started:
                    if serving.done():
                        serving.result()
                        raise AssertionError("Stage exited before startup")
                    await asyncio.sleep(.01)
                async with AsyncExitStack() as stack:
                    sockets = [await stack.enter_async_context(viewer(i)) for i in range(1, 5)]
                    with pytest.raises(InvalidStatus) as exc:
                        async with viewer(1):
                            pass
                    assert exc.value.response.status_code == 403
                    # Reopening one viewer must not start or rewind the shared producer.
                    await sockets[3].close()
                    for _ in range(30):
                        try:
                            sockets[3] = await stack.enter_async_context(viewer(4))
                            break
                        except InvalidStatus:
                            await asyncio.sleep(.02)
                    else:
                        raise AssertionError("Viewer capacity did not free after disconnect")
                    counts = await asyncio.gather(*(collect(ws, i) for i, ws in enumerate(sockets, 1)))
                    assert counts == [source.emitted] * 4
        finally:
            server.should_exit = True
            try:
                await asyncio.wait_for(serving, 5)
            finally:
                listener.close()

    asyncio.run(scenario())
