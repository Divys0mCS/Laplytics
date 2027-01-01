from datetime import datetime, timedelta, timezone
import json

import pytest
from pydantic import ValidationError

from app.prediction.historical.dataset import Dataset, Lap, Session, load_private


def sample():
    start=datetime(2024,1,1,tzinfo=timezone.utc)
    session=Session(meeting_key=1,session_key=1,kind="race",starts_at=start,
                    ends_at=start+timedelta(hours=2),drivers=(11,))
    lap=Lap(session_key=1,driver_number=11,lap_number=1,completed_at=start+timedelta(seconds=90),
            available_at=start+timedelta(seconds=91),duration_ms=90000,quality="clean")
    return Dataset(version="historical-pace-v1",classification="test_fixture",source="fixture:history",
                   authorization_reference="original test data",sessions=(session,),laps=(lap,))


def test_schema_roundtrip_and_fixture_classification(tmp_path):
    data=sample()
    assert Dataset.model_validate_json(data.model_dump_json())==data
    path=tmp_path/"fixture.json"
    path.write_text(data.model_dump_json())
    with pytest.raises(ValueError,match="authorized historical"):
        load_private(path,confirm_private_authorization=True)
    with pytest.raises(ValueError,match="Confirm"):
        load_private(tmp_path/"missing",confirm_private_authorization=False)


def test_reject_bad_scope_duplicate_and_false_provenance():
    data=sample()
    with pytest.raises(ValidationError):
        Dataset.model_validate(data.model_dump()|{"laps":(data.laps[0],data.laps[0])})
    with pytest.raises(ValidationError):
        Dataset.model_validate(data.model_dump()|{"classification":"authorized_historical"})
    bad=data.laps[0].model_dump()|{"driver_number":22}
    with pytest.raises(ValidationError):
        Dataset.model_validate(data.model_dump()|{"laps":(bad,)})
    with pytest.raises(ValidationError):
        Lap.model_validate(data.laps[0].model_dump()|{"duration_ms":True})


def test_bad_json_fields_rejected(tmp_path):
    p=tmp_path/"duplicate.json"
    p.write_text('{"version":"historical-pace-v1","version":"other"}')
    with pytest.raises(ValueError,match="Duplicate"):
        load_private(p,confirm_private_authorization=True)
