from dataclasses import replace

import pytest

from app.prediction.dataset import fixture_dataset, chronological_split, validate


def test_fixture_deterministic_and_split_by_whole_sessions():
    rows = fixture_dataset()
    assert rows == fixture_dataset()
    assert len(rows) == 1280
    split = chronological_split(rows)
    assert [len(p) for p in (split.train, split.calibration, split.test)] == [768, 256, 256]
    groups = [{r.session for r in p} for p in (split.train, split.calibration, split.test)]
    assert not groups[0] & groups[1] and not groups[1] & groups[2] and not groups[0] & groups[2]
    assert max(r.completed_at for r in split.train) < min(r.session_start for r in split.calibration)


@pytest.mark.parametrize("field,value", [("source", "openf1"), ("duration_ms", 0),
    ("duration_ms", float("nan")), ("lap", 2), ("driver", True)])
def test_invalid_laps_rejected(field, value):
    with pytest.raises(ValueError):
        validate([replace(fixture_dataset()[0], **{field: value})])


def test_duplicate_rejected():
    lap = fixture_dataset()[0]
    with pytest.raises(ValueError):
        validate([lap, lap])
