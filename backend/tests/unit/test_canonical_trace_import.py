import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.database.base import Base
from app.database.dependencies import get_db
from app.main import app
from app.database.models import LapModel, LapTraceModel
from app.schemas.telemetry import LapTraceResponse
from scripts.import_canonical_trace import store_export
from scripts.seed_historic_data import load_plan, seed


def test_import_timed_lap_and_read_through_api(monkeypatch):
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    with Session(engine) as db, db.begin():
        seed(db, load_plan("data/sample/sample_laps.csv", 2024, 10, ["RACE"]))
        lap = db.scalar(select(LapModel).order_by(LapModel.lap_id))
        sample = {
            "session_id": lap.session_id,
            "driver_id": lap.driver_id,
            "lap_id": lap.lap_id,
            "source": "openf1/car_data",
            "source_record_id": "sample-1",
            "lap_elapsed_ms": 500,
            "speed_kph": 180,
            "brake_active": False,
        }
        payload = {
            "manifest": {"sample_count": 2, "source_session_key": 9000,
                         "source_driver_number": 44, "source_lap_number": lap.lap_number},
            "samples": [sample, sample | {"source_record_id": "sample-2", "lap_elapsed_ms": 800}],
        }
        store_export(db, payload)
        store_export(db, payload)
        result = db.get(LapTraceModel, lap.lap_id)
        response = LapTraceResponse(lap_id=result.lap_id, source=result.source, samples=result.samples)
        assert [point.elapsed_seconds for point in response.samples] == [0.5, 0.8]
        assert response.samples[0].distance_m is None
        assert response.samples[0].brake_active is False

        payload["samples"][0]["driver_id"] += 100
        with pytest.raises(ValueError, match="identity"):
            store_export(db, payload)

        lap_id = lap.lap_id

    def test_database():
        with Session(engine) as db:
            yield db

    monkeypatch.setitem(app.dependency_overrides, get_db, test_database)
    try:
        with TestClient(app) as client:
            response = client.get(f"/api/v1/telemetry/laps/{lap_id}")
            assert response.status_code == 200
            assert response.json()["samples"][1]["elapsed_seconds"] == 0.8
    finally:
        engine.dispose()
