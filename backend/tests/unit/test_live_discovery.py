from datetime import datetime, timezone
import pytest
from app.live.discovery import discover_session

ROW = dict(session_key=10,meeting_key=1,session_name="Synthetic practice",date_start="2026-01-01T10:00:00Z",date_end="2026-01-01T11:00:00Z")
DRIVER = dict(session_key=10,driver_number=42,full_name="Fixture Driver",name_acronym="FIX")


def test_explicit_completed_session_and_scoped_driver_ids():
    m = discover_session("fixture",[ROW,ROW],[DRIVER,DRIVER,DRIVER | {"session_key":11,"driver_number":3}],session_key=10)
    assert m.session.session_key == 10
    assert m.driver_numbers == {42}


def test_auto_requires_unique_active_session():
    now = datetime(2026,1,1,10,30,tzinfo=timezone.utc)
    assert discover_session("fixture",[ROW],[DRIVER],now=now).session.session_key == 10
    with pytest.raises(ValueError,match="exactly one"):
        discover_session("fixture",[ROW,ROW | {"session_key":11}],[DRIVER],now=now)
    with pytest.raises(ValueError,match="exactly one"):
        discover_session("fixture",[ROW],[DRIVER],now=now.replace(hour=12))


def test_conflicting_driver_identity_rejected():
    with pytest.raises(ValueError,match="Conflicting"):
        discover_session("fixture",[ROW],[DRIVER,DRIVER | {"full_name":"Different"}],session_key=10)


def test_naive_timestamp_and_empty_driver_list_rejected():
    with pytest.raises(ValueError,match="timezone"):
        discover_session("fixture",[ROW | {"date_start":"2026-01-01T10:00:00"}],[DRIVER],session_key=10)
    with pytest.raises(ValueError):
        discover_session("fixture",[ROW],[],session_key=10)
