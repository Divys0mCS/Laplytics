from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.config.settings import settings
from app.database.base import Base
from app.database.dependencies import get_db
from app.database.models import LapTraceModel
from app.main import app
from scripts.import_telemetry import load_traces, store_traces
from scripts.seed_historic_data import load_plan, seed

DATA = Path(__file__).resolve().parents[2] / "data" / "sample"


def test_demo_import_is_repeatable_and_visible_through_api(monkeypatch):
    engine = create_engine("sqlite://", poolclass=StaticPool,
                           connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    plan = load_plan(DATA / "sample_laps.csv", 2024, 10, ["RACE"])
    traces = load_traces(DATA / "historical_demo_traces.csv")
    with Session(engine) as db, db.begin():
        seed(db, plan)
        for _ in range(2):
            store_traces(db, traces, season=2024, round_number=10,
                         session_type="RACE", source="Synthetic demo")
        assert db.scalar(select(func.count()).select_from(LapTraceModel)) == 2

    def override_database():
        with Session(engine) as db:
            yield db

    monkeypatch.setitem(app.dependency_overrides, get_db, override_database)
    monkeypatch.setattr(settings, "read_only_api", True)
    try:
        with TestClient(app) as client:
            assert "Lap comparison" in client.get("/").text
            assert client.get("/health/ready").status_code == 200
            listing = client.get("/api/v1/telemetry/laps?limit=1")
            assert listing.status_code == 200
            first, = listing.json()
            assert all(first[f"sector_{sector}_time_seconds"] > 0 for sector in (1, 2, 3))
            next_page = client.get("/api/v1/telemetry/laps",
                                   params={"after": first["lap_id"]}).json()
            assert len(next_page) == 1
            trace = client.get(f"/api/v1/telemetry/laps/{first['lap_id']}").json()
            assert trace["source"] == "Synthetic demo"
            assert len(trace["samples"]) >= 2
            assert client.get("/api/v1/telemetry/laps/9999").status_code == 404
            assert client.post("/api/v1/laps", json={}).status_code == 403
    finally:
        engine.dispose()


@pytest.mark.parametrize("second_sample", ["10,nan", "0,90", "-1,90"])
def test_invalid_telemetry_is_rejected(tmp_path, second_sample):
    path = tmp_path / "trace.csv"
    path.write_text("driver_name,lap_number,distance_m,speed_kph\n"
                    f"Driver,1,0,100\nDriver,1,{second_sample}\n", encoding="utf-8")
    with pytest.raises(ValueError):
        load_traces(path)


def test_unhealthy_database_returns_unavailable(monkeypatch):
    class UnavailableDatabase:
        def execute(self, statement):
            raise RuntimeError("unavailable")

    monkeypatch.setitem(app.dependency_overrides, get_db, UnavailableDatabase)
    with TestClient(app) as client:
        response = client.get("/health/ready")
    assert response.status_code == 503
    assert response.json() == {"detail": "Database unavailable"}
