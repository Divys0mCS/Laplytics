"""Migration and isolated PostgreSQL store acceptance (fictional source)."""
from sqlalchemy import select
from app.database.connection import SessionLocal
from app.database.models import ProcessedLapModel
from app.historical.processed_laps import read_processed_laps
from app.historical.processed_lap_store import save_laps,compare,catalog,session_catalog
from tests.fixtures.processed_lap_files import fixture,ENV


def test_processed_traces_postgres_storage(tmp_path):
    items=read_processed_laps(fixture(tmp_path),["AAA:1","BBB:2"],
        confirm_private_authorization=True,env=ENV)
    with SessionLocal.begin() as db:
        first=save_laps(db,items)
        assert [x["status"] for x in first]==["inserted","inserted"]
    with SessionLocal.begin() as db:
        assert db.scalar(select(ProcessedLapModel)).samples["speed_kph"][2] is None
        assert [x["status"] for x in save_laps(db,items)]==["unchanged","unchanged"]
        assert len(catalog(db,season=2025)["laps"])==2
        scope=session_catalog(db,season=2025)["sessions"][0]
        assert scope["lap_count"]==2 and scope["driver_count"]==2
        assert compare(db,first[0]["id"],first[1]["id"])["reference"]["samples"]["brake_active"][0] is True
