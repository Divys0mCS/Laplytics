from datetime import timedelta, timezone

import pytest

from app.prediction.historical.analysis import breakdown
from app.prediction.historical.model import qualify
from app.prediction.historical.provenance import corpus_fingerprint
from app.prediction.historical.shadow import replay_holdout
from test_historical_pace_features import research_fixture


def test_corpus_fingerprint_normalizes_order_and_timezones():
    data = research_fixture()
    offset = timezone(timedelta(hours=5, minutes=30))
    reordered = data.model_copy(update={
        "sessions": tuple(s.model_copy(update={"drivers": tuple(reversed(s.drivers)),
            "starts_at": s.starts_at.astimezone(offset), "ends_at": s.ends_at.astimezone(offset)})
            for s in reversed(data.sessions)),
        "laps": tuple(r.model_copy(update={"completed_at": r.completed_at.astimezone(offset),
            "available_at": r.available_at.astimezone(offset)}) for r in reversed(data.laps)),
    })
    assert corpus_fingerprint(data) == corpus_fingerprint(reordered)
    first, second = qualify(data), qualify(reordered)
    assert first.candidate == second.candidate and first.radius_ms == second.radius_ms
    assert first.report == second.report
    assert replay_holdout(reordered, first)["scored"] > 0


def test_changed_corpus_is_not_accepted_for_replay_or_breakdown():
    data = research_fixture()
    result = qualify(data)
    last = data.laps[-1]
    changes = [
        {"duration_ms": last.duration_ms + 100},
        {"quality": "unknown"},
        {"available_at": last.available_at + timedelta(seconds=2)},
    ]
    for change in changes:
        other = data.model_copy(update={"laps": (*data.laps[:-1], last.model_copy(update=change))})
        assert corpus_fingerprint(other) != result.corpus_fingerprint
        with pytest.raises(ValueError, match="different corpus"):
            replay_holdout(other, result)
        with pytest.raises(ValueError, match="different corpus"):
            breakdown(other, result)
    changed_ref = data.model_copy(update={"authorization_reference": "different declaration"})
    assert corpus_fingerprint(changed_ref) != result.corpus_fingerprint
