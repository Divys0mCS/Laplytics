"""Measure private archive processing and actual local WebSocket delivery separately."""
import asyncio
from datetime import datetime, timezone
import json
from math import ceil
import socket
from statistics import median
from time import perf_counter, process_time
import tracemalloc

from uvicorn import Config, Server
from websockets.asyncio.client import connect

from app.live.access import SourceMode
from app.live.staging.archive import ArchivedReplay
from app.live.staging.server import create_stage_app
from app.live.staging.state import StageState
from app.live.staging.transport import Packet


def benchmark_ingestion(config, packets):
    """Instrumented processing, excluding archive load and network; not production capacity."""
    config.require()
    if config.mode != SourceMode.REPLAY or not packets or tracemalloc.is_tracing():
        raise ValueError("Standalone replay benchmark required")
    state = StageState(config)
    tracemalloc.start()
    start, cpu = perf_counter(), process_time()
    try:
        for row in packets:
            state.consume(Packet(row.topic, row.payload, datetime.now(timezone.utc)))
        elapsed, cpu_elapsed = perf_counter()-start, process_time()-cpu
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    return {"records": len(packets), "accepted": state.accepted, "duplicates": state.duplicates,
            "conflicts": state.conflicts, "stale": state.stale, "wall_seconds": elapsed,
            "cpu_seconds": cpu_elapsed, "instrumented_records_per_second": len(packets)/elapsed if elapsed else None,
            "peak_traced_python_bytes": peak, "rss_measured": False}


def latency_summary(values):
    if not values:
        return {"samples": 0, "p50_ms": None, "p95_ms": None, "max_ms": None}
    ordered = sorted(values)
    return {"samples": len(values), "p50_ms": median(ordered),
            "p95_ms": ordered[ceil(len(ordered)*.95)-1], "max_ms": ordered[-1]}


async def benchmark_websocket(config, packets, *, driver, reference=None):
    """Real loopback socket at 10x historical playback; measures local delivery age."""
    config.require()
    if (config.mode != SourceMode.REPLAY or not packets or len(config.manifest.driver_numbers) > 4 or
        (packets[-1].observed_at-packets[0].observed_at).total_seconds() > 120 or
        driver not in config.manifest.driver_numbers or
        reference is not None and (reference == driver or reference not in config.manifest.driver_numbers)):
        raise ValueError("Benchmark needs a short explicit historical excerpt and driver pair")
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.bind(("127.0.0.1", 0))
    port = listener.getsockname()[1]
    origin = f"http://127.0.0.1:{port}"
    source = ArchivedReplay(packets, speed=10)
    app = create_stage_app(config, source.packets, port=port, interval=.1, max_seconds=25)
    server = Server(Config(app, log_level="warning", access_log=False, proxy_headers=False,
                           ws_max_size=1024, ws_max_queue=1))
    serving = asyncio.create_task(server.serve(sockets=[listener]))
    snapshots, largest, seen, latencies = 0, 0, set(), []
    terminal = None
    start = perf_counter()
    try:
        async with asyncio.timeout(30):
            while not server.started:
                if serving.done():
                    serving.result()
                    raise RuntimeError("Benchmark stage exited")
                await asyncio.sleep(.01)
            url = f"ws://127.0.0.1:{port}/api/stage/ws?driver={driver}"
            if reference is not None:
                url += f"&reference={reference}"
            async with connect(url, origin=origin, proxy=None, open_timeout=5, close_timeout=2,
                               max_size=2*1024*1024, max_queue=4) as viewer:
                while True:
                    raw = await viewer.recv()
                    arrival = datetime.now(timezone.utc)
                    snapshot = json.loads(raw)
                    snapshots += 1
                    largest = max(largest, len(raw.encode() if isinstance(raw, str) else raw))
                    if snapshot["mode"] != "replay" or snapshot["selected_driver"] != driver:
                        raise ValueError("Unexpected benchmark snapshot")
                    if snapshot["trace"]:
                        last = snapshot["trace"][-1]
                        key = last["observed_at"]
                        if key not in seen:
                            seen.add(key)
                            receipt = datetime.fromisoformat(last["received_at"])
                            age = (arrival-receipt).total_seconds()*1000
                            if age < 0:
                                raise ValueError("Local benchmark clock moved backwards")
                            latencies.append(age)
                    if snapshot["status"] in {"completed", "stopped", "failed"}:
                        terminal = snapshot
                        break
    finally:
        server.should_exit = True
        try:
            await asyncio.wait_for(serving, 5)
        finally:
            listener.close()
    diagnostic = terminal["diagnostics"]
    complete = (terminal["status"] == "completed" and diagnostic["received"] == len(packets)
                and diagnostic["invalid"] == 0 and diagnostic["conflicts"] == 0
                and len(latencies) >= 2 and snapshots >= 2)
    return {"classification": "private_local_historical_playback", "completed": complete,
            "playback_speed": 10, "snapshot_interval_ms": 100, "snapshots": snapshots,
            "largest_snapshot_bytes": largest, "elapsed_seconds": perf_counter()-start,
            "records_received": diagnostic["received"], "accepted": diagnostic["accepted"],
            "invalid": diagnostic["invalid"], "conflicts": diagnostic["conflicts"],
            "local_delivery_to_viewer": latency_summary(latencies),
            "original_provider_latency_measured": False, "production_live_enabled": False}


def benchmark_archive(config, packets, *, driver, reference=None):
    return {"classification": "private_historical_replay_benchmark",
            "ingestion": benchmark_ingestion(config, packets),
            "websocket": asyncio.run(benchmark_websocket(config, packets, driver=driver, reference=reference)),
            "production_capacity_verified": False}
