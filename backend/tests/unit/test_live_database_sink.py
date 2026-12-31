import asyncio
from sqlalchemy import create_engine, select, func
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
import pytest
from app.database.models.live_observation import LiveObservationModel, LiveSessionModel
from app.live.database_sink import DatabaseSink
from app.live.discovery import discover_session
from app.live.ingestion import RawEvent
from app.live.normalization import normalize_record

MANIFEST=discover_session("fixture",[dict(session_key=1,meeting_key=1,session_name="Test",date_start="2026-01-01T00:00:00Z",date_end="2026-01-01T01:00:00Z")],[dict(session_key=1,driver_number=1,full_name="Fixture")],session_key=1)
ROW=dict(session_key=1,driver_number=1,date="2026-01-01T00:00:01Z",speed=0)


def event(**changes): return normalize_record(RawEvent("car_data",ROW | changes),MANIFEST)


@pytest.fixture
def factory():
    engine=create_engine("sqlite://",poolclass=StaticPool,connect_args={"check_same_thread":False})
    LiveSessionModel.__table__.create(engine)
    LiveObservationModel.__table__.create(engine)
    yield sessionmaker(engine)
    engine.dispose()


def test_replay_twice_and_conflict(factory):
    sink=DatabaseSink(factory,MANIFEST)
    original=event()
    result=asyncio.run(sink.write_batch([original,event(speed=2),event(date="2026-01-01T00:00:02Z")]))
    assert (result.inserted,result.duplicates,result.conflicts)==(2,0,1)
    assert asyncio.run(sink.write_batch([event(),event(date="2026-01-01T00:00:02Z")])).duplicates==2
    with factory() as db:
        assert db.scalar(select(func.count()).select_from(LiveObservationModel))==2
        assert db.get(LiveObservationModel,original.record_id).evidence["channels"]["speed_kph"]==0


def test_outside_manifest_rejected_atomically(factory):
    with pytest.raises(ValueError,match="outside"):
        asyncio.run(DatabaseSink(factory,MANIFEST).write_batch([event(),event().model_copy(update={"driver_number":2})]))
    with factory() as db: assert db.scalar(select(func.count()).select_from(LiveObservationModel))==0
