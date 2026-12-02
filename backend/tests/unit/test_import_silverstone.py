from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.database.base import Base
from app.database.models import LapModel, LapTraceModel
from scripts.import_silverstone import import_pair


def test_import_creates_and_reuses_both_laps():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    rows = [{"date": f"2024-07-06T15:00:0{second}Z", "speed": 250}
            for second in (1, 2)]
    pair = [({"lap_number": lap, "lap_duration": 86.2,
              "date_start": "2024-07-06T15:00:00Z"}, rows) for lap in (20, 23)]
    with Session(engine) as db, db.begin():
        assert import_pair(db, pair) == import_pair(db, pair)
        assert db.scalar(select(func.count()).select_from(LapModel)) == 2
        assert db.scalar(select(func.count()).select_from(LapTraceModel)) == 2
    engine.dispose()


def test_release_check_reads_the_imported_pair(monkeypatch):
    from fastapi.testclient import TestClient
    from sqlalchemy.pool import StaticPool

    from app.database.dependencies import get_db
    from app.main import app
    from scripts.check_silverstone import check_pair

    engine = create_engine("sqlite://", poolclass=StaticPool,
                           connect_args={"check_same_thread": False})
    try:
        Base.metadata.create_all(engine)
        rows = [{"date": f"2024-07-06T15:00:0{second}Z", "speed": 250}
                for second in (1, 2)]
        pair = [({"lap_number": number, "lap_duration": duration,
                  "date_start": "2024-07-06T15:00:00Z"}, rows)
                for number, duration in [(20, 86.350), (23, 86.203)]]
        with Session(engine) as db, db.begin():
            import_pair(db, pair)

        def test_database():
            with Session(engine) as db:
                yield db

        monkeypatch.setitem(app.dependency_overrides, get_db, test_database)
        with TestClient(app) as client:
            assert check_pair(client) == [(20, 86.350, 2), (23, 86.203, 2)]
    finally:
        engine.dispose()
