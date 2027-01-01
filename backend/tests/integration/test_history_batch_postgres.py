"""Atomic mixed historical import on the isolated PostgreSQL integration DB."""
from sqlalchemy import select,func
from app.database.connection import SessionLocal
from app.database.models import HistoricalWeekendModel,ProcessedLapModel
from app.historical.batch_import import prepare_batch
from app.historical.batch_store import apply_batch
from tests.fixtures.history_batch_files import mixed
from tests.fixtures.processed_lap_files import ENV


def test_mixed_batch_persistence(tmp_path):
    mixed(tmp_path)
    batch=prepare_batch(tmp_path,"plan.json",confirm_private_authorization=True,env=ENV)
    with SessionLocal.begin() as db:
        result=apply_batch(db,batch,expected_fingerprint=batch.fingerprint)
        assert all(x["status"]=="inserted" for rows in result.values() for x in rows)
    with SessionLocal.begin() as db:
        result=apply_batch(db,batch,expected_fingerprint=batch.fingerprint)
        assert all(x["status"]=="unchanged" for rows in result.values() for x in rows)
        assert db.scalar(select(func.count()).select_from(HistoricalWeekendModel))==2
        assert db.scalar(select(func.count()).select_from(ProcessedLapModel))==2
