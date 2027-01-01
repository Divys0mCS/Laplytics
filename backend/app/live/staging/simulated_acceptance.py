"""Wall-clock synthetic staging acceptance over actual loopback WebSockets."""
import asyncio
from contextlib import AsyncExitStack
import json
import socket
from time import perf_counter

from uvicorn import Config, Server
from websockets.asyncio.client import connect
from websockets.exceptions import InvalidStatus

from app.live.staging.server import create_stage_app
from app.live.staging.soak_source import SoakSpec, SyntheticSoak

MAX_SNAPSHOT_BYTES = 1024 * 1024


async def simulated_live_trial(*, seconds=120, drivers=20, hz=4, gaps=(40,80)):
    if type(seconds) is not int or not 4<=seconds<=300 or not 4<=drivers<=24:
        raise ValueError("Use a bounded four-viewer simulated trial")
    spec=SoakSpec(seconds,drivers,hz,tuple(gaps),True)
    source=SyntheticSoak(spec)
    listener=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
    listener.bind(("127.0.0.1",0))
    port=listener.getsockname()[1]
    origin=f"http://127.0.0.1:{port}"
    app=create_stage_app(source.config,source.packets,port=port,interval=.25,max_seconds=seconds*2+12)
    server=Server(Config(app,log_level="error",proxy_headers=False,ws_max_size=1024,ws_max_queue=1))
    serving=asyncio.create_task(server.serve(sockets=[listener]))
    started=perf_counter()
    capacity_rejected=False

    async def collect(ws,number):
        seen_gap, recovered=set(),set()
        snapshots=maximum_bytes=0
        current=False
        while True:
            raw=await ws.recv()
            size=len(raw.encode("utf-8") if isinstance(raw,str) else raw)
            row=json.loads(raw)
            snapshots+=1
            maximum_bytes=max(maximum_bytes,size)
            if (size>MAX_SNAPSHOT_BYTES or row["mode"]!="fixture" or row["selected_driver"]!=number
                or len(row["drivers"])!=drivers or len(row["trace"])>app.state.stage.trace_limit
                or row["research"]["enabled"] or row["research"]["training_eligible"]):
                raise ValueError("Synthetic snapshot bound or gate violated")
            diagnostics=row["diagnostics"]
            gap=diagnostics["gap_count"]
            if row["status"]=="retrying":
                if row["trace"] or any(d["car"] is not None or d["location"] is not None for d in row["drivers"]):
                    raise ValueError("Stale data retained across simulated gap")
                seen_gap.add(gap)
            if row["status"]=="streaming" and row["analytics"]["current"]:
                current=True
                if gap:
                    recovered.add(gap)
            if row["status"] in {"completed","stopped","failed"}:
                return {"snapshots":snapshots,"max_snapshot_bytes":maximum_bytes,"current_seen":current,
                        "gaps_seen":sorted(seen_gap),"gaps_recovered":sorted(recovered),
                        "terminal":row["status"],"received":diagnostics["received"]}

    def viewer(number):
        return connect(f"ws://127.0.0.1:{port}/api/stage/ws?driver={number}",origin=origin,
                       open_timeout=3,close_timeout=1, max_size=MAX_SNAPSHOT_BYTES)

    try:
        async with asyncio.timeout(seconds*2+15):
            while not server.started:
                if serving.done():
                    serving.result()
                    raise ValueError("Loopback startup failed")
                await asyncio.sleep(.01)
            async with AsyncExitStack() as stack:
                sockets=[await stack.enter_async_context(viewer(i)) for i in range(1,5)]
                try:
                    async with viewer(1):
                        pass
                except InvalidStatus as exc:
                    capacity_rejected=exc.response.status_code==403
                reports=await asyncio.gather(*(collect(ws,i) for i,ws in enumerate(sockets,1)))
                state=app.state.stage
                counts={"accepted":state.accepted,"duplicates":state.duplicates,"conflicts":state.conflicts,
                        "stale":state.stale,"invalid":state.report.invalid}
                wall=perf_counter()-started
                expected=list(range(1,len(gaps)+1))
                checks={
                    "four_viewers_completed":all(r["terminal"]=="completed" and r["received"]==source.emitted
                                                and r["current_seen"] for r in reports),
                    "fifth_viewer_rejected":capacity_rejected,
                    "every_gap_observed_and_recovered":all(r["gaps_seen"]==expected and r["gaps_recovered"]==expected for r in reports),
                    "source_accounting":source.emitted==sum(counts.values()) and source.next_tick==seconds*hz,
                    "injected_packet_accounting":counts["duplicates"]==source.injected_duplicates
                        and counts["conflicts"]==source.injected_conflicts and counts["stale"]==source.injected_stale
                        and counts["invalid"]==source.injected_invalid,
                    "wall_clock_paced":wall>=seconds*.95,
                    "retry_accounting":source.skipped_ticks==state.report.retries==state.report.gap_count==len(gaps),
                }
                return {"classification":"fictional_wall_clock_loopback","passed":all(checks.values()),
                        "checks":checks,"seconds":seconds,"drivers":drivers,"hz":hz,
                        "wall_seconds":round(wall,3),"emitted":source.emitted,"packets":counts,
                        "viewers":reports,"production_live_enabled":False,"real_ml_enabled":False,
                        "provider_connection_verified":False}
    finally:
        server.should_exit=True
        try:
            await asyncio.wait_for(serving,5)
        finally:
            listener.close()
