"""Bounded real loopback WebSocket acceptance with fictional adapters only."""
import asyncio
from contextlib import AsyncExitStack
import json
from math import ceil
import socket
from time import perf_counter

from uvicorn import Config, Server
from websockets.asyncio.client import connect
from websockets.exceptions import InvalidStatus

from app.live.staging.offline_acceptance import ADAPTERS, fixture_adapter
from app.live.staging.server import create_stage_app
from app.live.staging.soak_source import SoakSpec

MAX_SNAPSHOT_BYTES = 1024 * 1024


def _require(condition, message):
    if not condition:
        raise ValueError(message)


async def verify_socket_adapter(adapter):
    """One stage, four viewers, one disconnect, one gap and one slow reader."""
    source, provider = fixture_adapter(SoakSpec(6, 4, 4, (2,), True), adapter,
                                       start=(start := asyncio.Event()))
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.bind(("127.0.0.1", 0))
    port = listener.getsockname()[1]
    origin = f"http://127.0.0.1:{port}"
    endpoint = f"ws://127.0.0.1:{port}/api/stage/ws"
    app = create_stage_app(source.config, provider.frames, port=port, interval=.1,
                           max_seconds=25, ingestion_diagnostics=provider.diagnostics)
    server = Server(Config(app, log_level="error", proxy_headers=False,
                           ws_max_size=1024, ws_max_queue=1, access_log=False))
    begin = perf_counter()
    serving = asyncio.create_task(server.serve(sockets=[listener]))
    capacity_rejected = foreign_origin_rejected = False

    def viewer(driver, *, request_origin=origin):
        return connect(f"{endpoint}?driver={driver}", origin=request_origin,
                       open_timeout=2, close_timeout=1, max_size=MAX_SNAPSHOT_BYTES, max_queue=1)

    async def reject(driver, request_origin=origin):
        try:
            async with viewer(driver, request_origin=request_origin):
                return False
        except InvalidStatus as exc:
            return exc.response.status_code == 403

    async def collect(ws, driver):
        current = gap = recovered = False
        snapshots = max_bytes = 0
        last_received = perf_counter()
        intervals = []
        while True:
            payload = await ws.recv()
            now = perf_counter()
            intervals.append((now - last_received) * 1000)
            last_received = now
            size = len(payload.encode("utf-8") if isinstance(payload, str) else payload)
            max_bytes = max(max_bytes, size)
            snapshots += 1
            row = json.loads(payload)
            _require(row["mode"] == "fixture" and row["selected_driver"] == driver
                     and len(row["drivers"]) == 4 and size <= MAX_SNAPSHOT_BYTES,
                     "Unexpected or oversized snapshot")
            _require(all(d["position"] is None and d["last_reported_lap"] is None
                         for d in row["drivers"]), "Unsupported timing reports were invented")
            quality = row["diagnostics"]["operational"]
            _require(not quality["provider_connection_verified"] and not quality["production_live_enabled"],
                     "Fixture claimed provider verification")
            if row["status"] == "streaming" and quality["ready_for_private_viewing"]:
                current = True
                if row["diagnostics"]["gap_count"]:
                    recovered = True
            if row["status"] == "retrying":
                _require(not row["trace"] and not quality["ready_for_private_viewing"]
                         and all(d["car"] is None and d["location"] is None for d in row["drivers"]),
                         "Stale observations survived source gap")
                gap = True
            if row["status"] in ("completed", "failed", "stopped"):
                _require(row["status"] == "completed" and current and gap and recovered
                         and row["diagnostics"]["attempts"] == 2
                         and row["diagnostics"]["retries"] == row["diagnostics"]["gap_count"] == 1
                         and not quality["ready_for_private_viewing"],
                         "Viewer failed to observe source recovery or completion")
                return {"snapshots": snapshots, "max_snapshot_bytes": max_bytes,
                        "received": row["diagnostics"]["received"],
                        "receive_interval_p95_ms": round(sorted(intervals)[ceil(.95 * len(intervals)) - 1], 3),
                        "observed_gap_and_recovery": True}
            if driver == 4:
                # A modestly slower client with a bounded receive queue.
                # This measures coexistence only, not a saturated TCP link.
                await asyncio.sleep(.18)

    try:
        async with asyncio.timeout(22):
            while not server.started:
                if serving.done():
                    serving.result()
                    raise ValueError("Loopback stage exited before startup")
                await asyncio.sleep(.01)
            # Cross-origin denial before the capacity limit is reached.
            foreign_origin_rejected = await reject(1, "http://invalid.example")
            _require(foreign_origin_rejected, "Foreign origin was accepted")
            async with AsyncExitStack() as stack:
                viewers = [await stack.enter_async_context(viewer(i)) for i in range(1, 5)]
                capacity_rejected = await reject(1)
                _require(capacity_rejected, "Fifth viewer was accepted")
                await viewers[3].close()
                for _ in range(50):
                    try:
                        viewers[3] = await stack.enter_async_context(viewer(4))
                        break
                    except InvalidStatus:
                        await asyncio.sleep(.02)
                else:
                    raise ValueError("Viewer slot did not release")
                start.set()
                reports = await asyncio.gather(*(collect(ws, i) for i, ws in enumerate(viewers, 1)))
                final = app.state.stage.report
                buffer = provider.diagnostics()
                _require(all(row["received"] == final.received for row in reports)
                         and final.attempts == 2 and final.gap_count == 1
                         and final.received == buffer["delivered"]
                         and buffer["enqueued"] == buffer["delivered"] + buffer["discarded"],
                         "Viewer or buffer accounting mismatch")
                return {"adapter": adapter, "passed": True, "viewers": len(reports),
                        "foreign_origin_rejected": foreign_origin_rejected,
                        "fifth_viewer_rejected": capacity_rejected, "viewer_reconnected": True,
                        "viewers_observed_recovery": sum(r["observed_gap_and_recovery"] for r in reports),
                        "received": final.received, "source_gap_count": final.gap_count,
                        "max_snapshot_bytes": max(r["max_snapshot_bytes"] for r in reports),
                        "snapshot_count": sum(r["snapshots"] for r in reports),
                        "receive_interval_p95_ms_by_viewer": [r["receive_interval_p95_ms"] for r in reports],
                        "buffer": buffer, "wall_seconds": round(perf_counter() - begin, 3)}
    finally:
        server.should_exit = True
        try:
            await asyncio.wait_for(serving, 5)
        finally:
            listener.close()


async def verify_offline_sockets():
    results = [await verify_socket_adapter(adapter) for adapter in ADAPTERS]
    return {"classification": "fictional_loopback_websocket_acceptance",
            "passed": all(row["passed"] for row in results),
            "production_live_enabled": False, "provider_connection_verified": False,
            "adapters": results,
            "limitations": ["Real WebSockets on loopback only; no external provider or public host.",
                            "Four-viewer private-stage limit, not public concurrency capacity.",
                            "Receive intervals include configured snapshot cadence and client scheduling.",
                            "Slow reader is illustrative and does not prove behavior on a saturated link.",
                            "Source gap is deliberately simulated."]}
