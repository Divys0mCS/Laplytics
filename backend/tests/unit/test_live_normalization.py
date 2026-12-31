import asyncio
from datetime import timedelta
import pytest
from app.live.ingestion import RawEvent
from app.live.discovery import discover_session
from app.live.normalization import normalize_record
from app.live.memory_sink import MemorySink

MANIFEST=discover_session("fixture",[dict(session_key=1,meeting_key=1,session_name="Test",date_start="2026-01-01T00:00:00Z",date_end="2026-01-01T01:00:00Z")],[dict(session_key=1,driver_number=1,full_name="Fixture")],session_key=1)
ROW=dict(session_key=1,driver_number=1,date="2026-01-01T00:00:01Z",speed=0,brake=0)


def normal(row=ROW,topic="car_data"):
    return normalize_record(RawEvent(topic,row),MANIFEST)


def test_binary_brake_missing_and_location_are_distinct():
    assert normal().channels.brake_active is False
    assert normal(ROW | {"brake":100}).channels.brake_active is True
    assert normal(ROW | {"brake":None}).channels.brake_active is None
    location=normal(ROW | {"x":-5,"y":0},"v1/location")
    assert location.channels.x == -5
    assert location.record_id != normal().record_id


@pytest.mark.parametrize("override",[{"brake":50},{"brake":True},{"n_gear":9},{"driver_number":2},{"session_key":2},{"meeting_key":2},{"date":"2026-01-01T00:00:01"},{"speed":float('nan')}])
def test_reject_invalid_provider_records(override):
    with pytest.raises(ValueError): normal(ROW | override)


def test_duplicate_and_conflicting_corrections_are_distinguished():
    event=normal(); second=event.model_copy(update={"received_at":event.received_at+timedelta(seconds=1)})
    correction=normal(ROW | {"speed":10})
    sink=MemorySink()
    result=asyncio.run(sink.write_batch([event,second,correction]))
    assert (result.inserted,result.duplicates,result.conflicts)==(1,1,1)
    assert sink.records[event.record_id]==event
    assert asyncio.run(sink.write_batch([event])).duplicates==1


def test_capacity_failure_leaves_batch_uncommitted():
    sink=MemorySink(1)
    with pytest.raises(RuntimeError):
        asyncio.run(sink.write_batch([normal(),normal(ROW | {"date":"2026-01-01T00:00:02Z"})]))
    assert not sink.records
