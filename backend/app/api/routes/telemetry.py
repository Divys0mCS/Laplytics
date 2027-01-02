"""API routes for historical telemetry analysis."""

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.dependencies import get_db
from app.database.models import DriverModel, LapModel, LapTraceModel, RaceModel, SessionModel, TeamModel
from app.schemas.telemetry import LapTraceResponse, TraceLapOption

from app.schemas.telemetry import TelemetryAnalysisResponse
from app.services.telemetry_service import TelemetryService

router = APIRouter(
    tags=["telemetry"],
)




@router.get(
    "/summary",
    response_model=TelemetryAnalysisResponse,
)
def get_telemetry_summary() -> dict:
    """Return telemetry summaries for the bundled sample data."""

    backend_dir = Path(__file__).resolve().parents[3]

    laps_csv_path = (
        backend_dir / "data" / "sample" / "sample_laps.csv"
    )
    telemetry_csv_path = (
        backend_dir / "data" / "sample" / "sample_telemetry.csv"
    )

    service = TelemetryService()

    return service.analyze(
        laps_csv_path=laps_csv_path,
        telemetry_csv_path=telemetry_csv_path,
    )




@router.get("/laps", response_model=list[TraceLapOption])
def list_trace_laps(
    db: Session = Depends(get_db),
    after: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=200),
):
    statement = (
        select(
            LapModel.lap_id, RaceModel.season, RaceModel.round_number,
            RaceModel.name.label("race"), SessionModel.session_type.label("session"),
            DriverModel.name.label("driver"), TeamModel.name.label("team"), LapModel.lap_number, LapModel.lap_time_seconds,
            LapModel.sector_1_time_seconds, LapModel.sector_2_time_seconds,
            LapModel.sector_3_time_seconds,
        )
        .select_from(LapModel)
        .join(LapTraceModel, LapTraceModel.lap_id == LapModel.lap_id)
        .join(DriverModel, DriverModel.driver_id == LapModel.driver_id)
        .outerjoin(TeamModel, TeamModel.team_id == LapModel.team_id)
        .join(SessionModel, SessionModel.session_id == LapModel.session_id)
        .join(RaceModel, RaceModel.race_id == SessionModel.race_id)
        .where(LapModel.lap_id > after)
        .order_by(LapModel.lap_id)
        .limit(limit)
    )
    return [dict(row) for row in db.execute(statement).mappings()]


@router.get("/laps/{lap_id}", response_model=LapTraceResponse)
def read_lap_trace(lap_id: int, db: Session = Depends(get_db)):
    trace = db.get(LapTraceModel, lap_id)
    if trace is None:
        raise HTTPException(404, "No telemetry for this lap")
    return LapTraceResponse(lap_id=trace.lap_id, source=trace.source, samples=trace.samples)
