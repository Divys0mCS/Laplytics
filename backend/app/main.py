from contextlib import asynccontextmanager
import logging
from time import monotonic

from fastapi import FastAPI, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pathlib import Path
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.error_handlers import (
    file_not_found_handler,
    generic_exception_handler,
)
from app.api.routes.live_stream import router as live_stream_router
from app.api.routes.historical import router as historical_router
from app.api.routes.weekend_history import router as weekend_history_router
from app.api.routes.processed_laps import router as processed_laps_router
from app.api.routes.analysis import router as analysis_router
from app.api.routes.drivers import router as drivers_router
from app.api.routes.laps import router as laps_router
from app.api.routes.races import router as races_router
from app.api.routes.sessions import router as sessions_router
from app.api.routes.teams import router as teams_router
from app.api.routes.tracks import router as tracks_router
from app.api.routes.telemetry import router as telemetry_router
from app.config.settings import settings
from app.database.dependencies import get_db

from app.services.visitor_budget import VisitorBudget
from app.ui_assets import model_info, model_asset

historical_budget = VisitorBudget()
logger = logging.getLogger("uvicorn.error")

@asynccontextmanager
async def lifespan(application: FastAPI):
    application.state.live_runtime = None
    application.state.dashboard_runtime = None
    try:
        yield
    finally:
        for key in ("live_runtime", "dashboard_runtime"):
            runtime = getattr(application.state, key)
            if runtime is not None:
                await runtime.close()
            setattr(application.state, key, None)


app = FastAPI(
    lifespan=lifespan,
    title="Laplytics API",
    version="0.1.0",
    openapi_url=None if settings.environment == "production" else "/openapi.json",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in settings.cors_origins.split(",")],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
)

app.add_exception_handler(
    FileNotFoundError,
    file_not_found_handler,
)

app.add_exception_handler(
    Exception,
    generic_exception_handler,
)


@app.get("/health")
def health_check(response: Response) -> dict[str, str]:
    response.headers["Cache-Control"] = "no-store"
    return {"status": "ok"}


@app.get("/health/ready")
def readiness_check(response: Response, db: Session = Depends(get_db)) -> dict[str, str]:
    response.headers["Cache-Control"] = "no-store"
    try:
        db.execute(text("SELECT 1"))
    except Exception as exc:
        raise HTTPException(503, "Database unavailable", headers={"Cache-Control": "no-store"}) from exc
    return {"status": "ready", "database": "healthy"}


app.include_router(historical_router, prefix="/api/v1/historical")
app.include_router(weekend_history_router, prefix="/api/v1/weekend-history")
app.include_router(processed_laps_router, prefix="/api/v1/processed-traces")
app.include_router(analysis_router, prefix="/api/v1/analysis")
app.include_router(tracks_router, prefix="/api/v1/tracks")
app.include_router(races_router, prefix="/api/v1/races")
app.include_router(drivers_router, prefix="/api/v1/drivers")
app.include_router(teams_router, prefix="/api/v1/teams")
app.include_router(sessions_router, prefix="/api/v1/sessions")
app.include_router(laps_router, prefix="/api/v1/laps")
app.include_router(telemetry_router, prefix="/api/v1/telemetry")


app.include_router(live_stream_router, prefix="/api/v1/live")

# Register exact private-model paths before the ordinary static web mount.
@app.get("/api/v1/ui/car-model", include_in_schema=False)
def car_model_info(request: Request):
    return model_info(request, enabled=settings.enable_private_car_model, environment=settings.environment)


@app.get("/assets/models/{name}", include_in_schema=False)
def car_model_asset(name: str, request: Request):
    return model_asset(name, request, enabled=settings.enable_private_car_model, environment=settings.environment)


app.mount("/", StaticFiles(directory=Path(__file__).parent / "web", html=True), name="explorer")


@app.middleware("http")
async def enforce_public_api_policy(request: Request, call_next):
    production = settings.environment == "production"
    if (production or settings.read_only_api) and request.method not in {"GET", "HEAD", "OPTIONS"}:
        return JSONResponse({"detail": "This deployment exposes a read-only API"}, status_code=403)

    path = request.url.path
    historical = path == "/api/v1/historical" or path.startswith("/api/v1/historical/")
    if not production or not historical:
        return await call_next(request)

    start = monotonic()
    peer = request.client.host if request.client else "unknown"
    retry = historical_budget.admit(peer)
    if retry:
        response = JSONResponse(
            {"detail": "Historical request limit reached. Try again shortly."},
            status_code=429, headers={"Retry-After": str(retry)},
        )
    else:
        response = await call_next(request)
    logger.info("historical_request status=%s duration_ms=%d", response.status_code,
                round((monotonic() - start) * 1000))
    return response
