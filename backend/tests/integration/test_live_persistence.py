import asyncio
from sqlalchemy import select, func
from sqlalchemy.orm import sessionmaker
from app.database.connection import engine
from app.database.models.live_observation import LiveObservationModel
from app.live.database_sink import DatabaseSink
from app.live.discovery import discover_session
from app.live.ingestion import RawEvent
from app.live.normalization import normalize_record


def test_live_persistence_replay_idempotence():
    manifest=discover_session("fixture",[dict(session_key=1,meeting_key=1,session_name="Test",date_start="2026-01-01T00:00:00Z",date_end="2026-01-01T01:00:00Z")],[dict(session_key=1,driver_number=1,full_name="Fixture")],session_key=1)
    raw=RawEvent("car_data",dict(session_key=1,driver_number=1,date="2026-01-01T00:00:01Z",speed=0))
    factory=sessionmaker(engine)
    sink=DatabaseSink(factory,manifest)
    assert asyncio.run(sink.write_batch([normalize_record(raw,manifest)])).inserted==1
    assert asyncio.run(sink.write_batch([normalize_record(raw,manifest)])).duplicates==1
    with factory() as db: assert db.scalar(select(func.count()).select_from(LiveObservationModel))==1
