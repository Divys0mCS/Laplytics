"""Standalone local operator dashboard; never mounted on app.main."""
import asyncio
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI,HTTPException,Request,WebSocket,WebSocketDisconnect
from fastapi.encoders import jsonable_encoder
from fastapi.responses import FileResponse,JSONResponse
from fastapi.staticfiles import StaticFiles
from app.ui_assets import model_info, model_asset

from app.live.staging.config import StageConfig
from app.live.staging.lifecycle import run_stage
from app.live.staging.operational import operational_status
from app.live.staging.state import StageState

APP_DIR=Path(__file__).resolve().parents[2]
LOCAL_FILES={"stage.js":"stage.js","stage.css":"stage.css","index.html":"index.html","viewer-state.mjs":"viewer-state.mjs"}
SHARED_FILES={"style.css","live.css","live-charts.mjs","live-map.mjs","trace-tools.mjs",
              "pitwall-theme.css","pitwall-layout.css","laplytics-logo.webp","car-config.mjs","car-viewer.mjs","car-geometry.mjs"}


def create_stage_app(config: StageConfig,source_factory, *,port=8765,max_seconds=21600,interval=1.0,ingestion_diagnostics=None):
    if not 1024<=port<=65535 or not .1<=interval<=5 or not 0<max_seconds<=21600:
        raise ValueError("Invalid local stage configuration")
    config.require()
    state=StageState(config,ingestion_diagnostics=ingestion_diagnostics)
    host=f"127.0.0.1:{port}"
    origin="http://"+host
    active=0
    # Standalone stage deliberately has no dependency on database settings.
    private_car = os.environ.get("ENABLE_PRIVATE_CAR_MODEL", "false").lower() == "true"
    environment = os.environ.get("ENVIRONMENT", "development").strip().lower()

    @asynccontextmanager
    async def lifespan(app):
        task=asyncio.create_task(run_stage(config,source_factory,state.consume,state.clear_current,
                                          state.report,max_seconds=max_seconds))
        try:
            yield
        finally:
            task.cancel()
            await asyncio.gather(task,return_exceptions=True)
            state.clear_current()

    app=FastAPI(lifespan=lifespan,docs_url=None,redoc_url=None,openapi_url=None)
    app.state.stage=state

    def permitted(conn, *,websocket=False):
        origins=conn.headers.getlist("origin")
        return (conn.client is not None and conn.client.host=="127.0.0.1"
                and conn.headers.getlist("host")==[host]
                and (origins==[origin] if websocket else origins in ([],[origin])))

    @app.middleware("http")
    async def local_only(request: Request,call_next):
        if not permitted(request):
            return JSONResponse({"detail":"Local staging only"},status_code=403)
        response=await call_next(request)
        response.headers["Cache-Control"]="no-store"
        response.headers["X-Content-Type-Options"]="nosniff"
        response.headers["Referrer-Policy"]="no-referrer"
        response.headers["Content-Security-Policy"]=(
            "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' blob: data:; "
            f"connect-src 'self' blob: ws://{host}; frame-ancestors 'none'; base-uri 'none'")
        return response

    @app.get("/")
    async def index():
        return FileResponse(APP_DIR/"staging_web"/"index.html")

    @app.get("/assets/{name}")
    async def asset(name: str):
        if name in LOCAL_FILES:
            return FileResponse(APP_DIR/"staging_web"/LOCAL_FILES[name])
        if name in SHARED_FILES:
            return FileResponse(APP_DIR/"web"/name)
        raise HTTPException(404,"Unknown asset")

    @app.get("/api/v1/ui/car-model")
    async def car_model_info(request: Request):
        return model_info(request, enabled=private_car, environment=environment)

    @app.get("/assets/models/{name}")
    async def car_model_asset(name: str, request: Request):
        return model_asset(name, request, enabled=private_car, environment=environment)

    app.mount("/assets/vendor/three", StaticFiles(directory=APP_DIR/"web"/"vendor"/"three"), name="three")

    @app.get("/api/stage/manifest")
    async def manifest():
        return {"mode":config.mode.value,"manifest":config.manifest}

    @app.get("/api/stage/health")
    async def health():
        return JSONResponse(state.diagnostics(), status_code=503 if state.report.status == "failed" else 200)

    @app.get("/api/stage/ready")
    async def ready():
        result = operational_status(state)
        return JSONResponse(result, status_code=200 if result["ready_for_private_viewing"] else 503)

    @app.websocket("/api/stage/ws")
    async def websocket(socket: WebSocket,driver: int,reference: int | None=None):
        nonlocal active
        if (not permitted(socket,websocket=True) or active>=4 or driver not in config.manifest.driver_numbers
            or reference is not None and reference not in config.manifest.driver_numbers):
            await socket.close(code=1008)
            return
        active+=1
        tasks=set()
        try:
            await asyncio.wait_for(socket.accept(),3)
            async def send():
                while True:
                    snapshot=state.snapshot(driver,reference)
                    await asyncio.wait_for(socket.send_json(jsonable_encoder(snapshot)),3)
                    if state.report.status in ("completed","stopped","failed"):
                        return
                    await asyncio.sleep(interval)
            async def receive():
                # Read-only; any client application message closes the stream.
                await socket.receive()
            tasks={asyncio.create_task(send()),asyncio.create_task(receive())}
            done,_=await asyncio.wait(tasks,return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                task.result()
        except (TimeoutError,WebSocketDisconnect,OSError,RuntimeError):
            pass
        finally:
            for task in tasks:
                if not task.done():
                    task.cancel()
            if tasks:
                await asyncio.gather(*tasks,return_exceptions=True)
            active-=1
            try:
                await socket.close()
            except (WebSocketDisconnect,OSError,RuntimeError):
                pass
    return app
