"""Read-only synthetic WebSocket endpoint, explicitly disabled in production."""
import asyncio
from dataclasses import asdict
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, WebSocket, WebSocketDisconnect

from app.config.settings import settings
from app.live.stream_broker import Selection, StreamCapacity
from app.live.dashboard_fixture import SESSION_KEY, circuit_geometry, dashboard_source
from app.live.stream_contract import Cursor, HeartbeatFrame
from app.live.stream_runtime import FixtureRuntime

router = APIRouter()
SEND_TIMEOUT = 5.0
HEARTBEAT_INTERVAL = 10.0


def enabled() -> bool:
    return settings.enable_live_fixture and settings.environment in {"development", "test"}


def runtime_key(session_key: int):
    return {1: "live_runtime", SESSION_KEY: "dashboard_runtime"}.get(session_key)


def origin_allowed(socket: WebSocket) -> bool:
    # WebSockets are not covered by the HTTP CORS middleware. Never accept '*'
    # or origin-less clients here; local CLI clients can provide a valid Origin.
    allowed = {o.strip() for o in settings.live_fixture_origins.split(",")
               if o.strip().startswith(("http://", "https://"))}
    origins = socket.headers.getlist("origin")
    return len(origins) == 1 and origins[0] in allowed


def parse_subscription(socket: WebSocket):
    if len(socket.scope["query_string"]) > 2048:
        raise ValueError("Query too large")
    params = socket.query_params
    allowed = {"drivers", "topics", "epoch", "after"}
    if any(k not in allowed or len(params.getlist(k)) != 1 for k in params):
        raise ValueError("Unexpected or repeated parameter")
    drivers = params.get("drivers", "")
    topics = params.get("topics", "")
    driver_parts = drivers.split(",") if drivers else []
    if len(driver_parts) > 100 or any(not d.isascii() or not d.isdecimal() or len(d) > 10
                                    or int(d) < 1 for d in driver_parts):
        raise ValueError("Invalid driver selection")
    selection = Selection(frozenset(int(d) for d in driver_parts),
                          frozenset(topics.split(",")) if topics else frozenset())
    epoch, after = params.get("epoch"), params.get("after")
    if (epoch is None) != (after is None):
        raise ValueError("Incomplete cursor")
    if after is not None:
        if not after.isascii() or not after.isdecimal() or len(after) > 16:
            raise ValueError("Invalid cursor")
        return selection, Cursor(epoch=UUID(epoch), sequence=int(after))
    return selection, None


async def _send_frames(socket, runtime, sub, initial):
    async def send(frame):
        await asyncio.wait_for(socket.send_text(frame.model_dump_json()), SEND_TIMEOUT)
    for frame in initial:
        if sub.closed:
            return 1013
        await send(frame)
    if getattr(initial[-1], "status", None) in ("completed", "failed"):
        return 1000 if initial[-1].status == "completed" else 1011
    while True:
        try:
            frame = await asyncio.wait_for(sub.receive(), HEARTBEAT_INTERVAL)
        except TimeoutError:
            # Heartbeats demonstrate liveness; never advance the resume cursor.
            state = runtime.broker.state
            frame = HeartbeatFrame(**state.scope, cursor=state.cursor)
        if frame is None or sub.closed:
            return 1013
        await send(frame)
        if frame.type == "status" and frame.status in ("completed", "failed"):
            return 1000 if frame.status == "completed" else 1011


async def _receive_disconnect(socket):
    message = await socket.receive()
    # This protocol is immutable, read-only, and query-subscribed. Reject any
    # application messages rather than allocating an inbound command queue.
    return None if message["type"] == "websocket.disconnect" else 1008


@router.websocket("/sessions/{session_key}/ws")
async def live_session(socket: WebSocket, session_key: int):
    key = runtime_key(session_key)
    if not enabled() or key is None or not origin_allowed(socket):
        await socket.close(code=1008)
        return
    try:
        selection, after = parse_subscription(socket)
    except ValueError:
        await socket.close(code=1008)
        return
    # Lazily create state only inside the ASGI lifecycle, after policy checks.
    if not hasattr(socket.app.state, key):
        await socket.close(code=1013)
        return
    runtime = getattr(socket.app.state, key)
    if runtime is None:
        runtime = FixtureRuntime() if session_key == 1 else FixtureRuntime(source=dashboard_source())
        setattr(socket.app.state, key, runtime)
    broker = runtime.broker
    if runtime.active_sockets >= broker.max_clients:
        await socket.close(code=1013)
        return
    try:
        sub, initial = broker.subscribe(selection, after)
    except StreamCapacity:
        await socket.close(code=1013)
        return
    except ValueError:
        await socket.close(code=1008)
        return
    runtime.active_sockets += 1
    tasks = set()
    code = None
    try:
        await asyncio.wait_for(socket.accept(), SEND_TIMEOUT)
        runtime.start()
        sender = asyncio.create_task(_send_frames(socket, runtime, sub, initial))
        receiver = asyncio.create_task(_receive_disconnect(socket))
        tasks = {sender, receiver}
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        # Prefer the disconnect result if both finished together.
        code = receiver.result() if receiver in done else sender.result()
    except TimeoutError:
        code = 1013
    except (WebSocketDisconnect, OSError):
        pass
    finally:
        for task in tasks:
            if not task.done():
                task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        broker.unsubscribe(sub)
        if code is not None:
            try:
                await asyncio.wait_for(socket.close(code=code), SEND_TIMEOUT)
            except (WebSocketDisconnect, OSError, RuntimeError, TimeoutError):
                pass
            finally:
                runtime.active_sockets -= 1
        else:
            runtime.active_sockets -= 1


@router.get("/health")
async def stream_health(request: Request):
    """No DB query, credentials, provider data or implicit producer start."""
    if not enabled():
        raise HTTPException(status_code=404, detail="Live fixture disabled")
    return health_for(request, 1)


@router.get("/sessions/{session_key}/health")
async def session_health(request: Request, session_key: int):
    return health_for(request, session_key)


def health_for(request: Request, session_key: int):
    key = runtime_key(session_key)
    if not enabled() or key is None:
        raise HTTPException(status_code=404, detail="Live fixture disabled or unknown session")
    runtime = getattr(request.app.state, key, None)
    if runtime is None:
        return {"mode": "fixture", "status": "idle", "started": False}
    state = runtime.broker.state
    return {
        "mode": "fixture", "status": state.status, "started": runtime.task is not None,
        "cursor": state.cursor.model_dump(mode="json"), "active_sockets": runtime.active_sockets,
        "ingestion": asdict(runtime.stats), "stream": runtime.broker.diagnostics(),
    }


@router.get("/sessions/{session_key}/circuit")
async def session_circuit(session_key: int):
    if not enabled() or session_key != SESSION_KEY:
        raise HTTPException(status_code=404, detail="Synthetic circuit unavailable")
    return circuit_geometry()


@router.get("/sessions/{session_key}/prediction")
async def session_prediction(request: Request, session_key: int, driver: int,
                             completed_laps: int, epoch: UUID):
    """Forecast the next lap from a running, already-started synthetic stream."""
    from fastapi.responses import JSONResponse
    from app.live.dashboard_fixture import DRIVERS
    from app.prediction.live import live_prediction

    if not enabled() or session_key!=SESSION_KEY or driver not in {d[0] for d in DRIVERS}:
        raise HTTPException(status_code=404, detail="Synthetic prediction unavailable")
    if not 0<=completed_laps<=2:
        raise HTTPException(status_code=422, detail="Invalid completed lap count")
    runtime = getattr(request.app.state, "dashboard_runtime", None)
    result = (live_prediction(runtime.broker.state,driver,completed_laps,epoch) if runtime else
              {"status":"unavailable","reason":"stream_not_started","mode":"fixture",
               "session_key":SESSION_KEY,"driver_number":driver,
               "completed_laps":completed_laps,"epoch":str(epoch)})
    return JSONResponse(result, headers={"Cache-Control":"no-store"})
