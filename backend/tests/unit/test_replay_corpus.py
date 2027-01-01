"""Fictional archives generated locally, never marketed as real circuit evidence."""
from datetime import datetime, timedelta, timezone

import pytest

from app.live.access import LiveAccessPolicy, SourceMode
from app.live.discovery import discover_session
from app.live.staging.archive_fetch import save_archive
from app.live.staging.config import REPLAY_SOURCE, StageConfig
from app.live.staging.corpus import CorpusSample, review_corpus

ENV = {"LAPLYTICS_REPLAY_APPROVAL_REFERENCE": "fictional test"}
POLICY = LiveAccessPolicy(provider_approved=True, persistence_approved=True, approval_reference="fictional test")


def make_sample(tmp_path, index, *, seconds=20, start=None, end=None, session_key=None, meeting_key=None, offset=0, directory=None):
    start = start or datetime(2025, 1, 1, tzinfo=timezone.utc) + timedelta(days=index)
    end = end or start+timedelta(seconds=seconds)
    session_key, meeting_key = session_key or 700+index, meeting_key or 800+index
    manifest = discover_session(REPLAY_SOURCE,
        [dict(session_key=session_key, meeting_key=meeting_key, session_name="Fictional test",
              date_start=start.isoformat(), date_end=end.isoformat())],
        [dict(session_key=session_key, driver_number=n, full_name=f"Example {n}") for n in (11, 22)], session_key=session_key)
    config = StageConfig(manifest, SourceMode.REPLAY, POLICY)
    data = {"car": [], "location": []}
    for tick in range(offset, offset+seconds):
        for i, driver in enumerate((11, 22)):
            row = dict(session_key=session_key, meeting_key=meeting_key, driver_number=driver,
                       date=(start+timedelta(seconds=tick)).isoformat())
            data["car"].append(dict(row, speed=180+i*10+(tick%20), throttle=80, brake=0, n_gear=5, rpm=9000))
            data["location"].append(dict(row, x=tick*10, y=i*30+tick))
    path = directory or tmp_path/f"fixture-{index}"
    save_archive(config, data, path)
    return CorpusSample(900+index, path)


def test_three_distinct_sessions(tmp_path):
    samples = [make_sample(tmp_path, i) for i in range(3)]
    result = review_corpus(samples, confirm_private_authorization=True, env=ENV)
    assert result["assessment"] == "coverage_passed"
    assert result["sessions"] == result["declared_circuits"] == 3
    assert result["observations"] == 240
    assert not result["source_accuracy_verified"] and not result["real_ml_enabled"]


def test_circuit_scope_and_duplicate_rejected(tmp_path):
    samples = [make_sample(tmp_path, i) for i in range(3)]
    repeated = [CorpusSample(10, s.directory) for s in samples]
    assert review_corpus(repeated, confirm_private_authorization=True, env=ENV)["assessment"] == "coverage_limited"
    with pytest.raises(ValueError):
        review_corpus([samples[0]]*3, confirm_private_authorization=True, env=ENV)
    with pytest.raises(ValueError):
        review_corpus(samples, confirm_private_authorization=False, env=ENV)
    other = make_sample(tmp_path, 4, meeting_key=800)
    with pytest.raises(ValueError):
        review_corpus([samples[0], samples[1], other], confirm_private_authorization=True, env=ENV)
