from datetime import timedelta

import pytest
from app.live.access import LiveAccessPolicy, SourceMode
from app.live.normalization import normalize_record
from app.live.replay import FIXTURE_PATH, load_replay
from app.live.stream_state import StreamState


def setup_state(size=4):
    policy = LiveAccessPolicy()
    source = load_replay(FIXTURE_PATH, mode=SourceMode.FIXTURE,
                         policy=policy, session_key=1, speed=0)
    state = StreamState(source.manifest, source.mode, policy, history_size=size)
    state.transition("running")
    return state, [normalize_record(raw, source.manifest) for raw in source.records]


def test_bounded_history_snapshot_and_duplicates():
    state, events = setup_state()
    for obs in events:
        state.append(obs)
    assert state.sequence == 6 and state.duplicates == 1
    assert [f.cursor.sequence for f in state.history] == [3, 4, 5, 6]
    snap = state.snapshot()
    assert len(snap.observations) == 4
    assert snap.cursor.sequence == 6
    assert len(state._seen) == 4


def test_late_sample_does_not_regress_snapshot():
    state, events = setup_state()
    newer = events[0].model_copy(update={"observed_at": events[0].observed_at + timedelta(seconds=2)})
    state.append(newer)
    state.append(events[0])
    assert state.sequence == 2
    assert state.snapshot().observations[0].observation == newer


def test_conflicting_duplicate_first_evidence_wins():
    state, events = setup_state()
    state.append(events[0])
    changed = events[0].model_copy(update={"channels": events[0].channels.model_copy(update={"speed_kph": 0.0})})
    assert state.append(changed) is None
    assert state.conflicts == 1
    assert state.snapshot().observations[0].observation == events[0]


def test_state_policy_and_lifecycle():
    state, events = setup_state()
    with pytest.raises(ValueError):
        StreamState(state.manifest, SourceMode.PROVIDER, LiveAccessPolicy())
    with pytest.raises(ValueError):
        state.append(events[0].model_copy(update={"session_key": 5}))
    state.transition("completed")
    with pytest.raises(ValueError):
        state.append(events[0])
    with pytest.raises(ValueError):
        state.transition("running")


def test_snapshot_remembers_latest_even_after_history_eviction():
    state, events = setup_state(1)
    state.append(events[0])
    state.append(events[1])
    assert state.append(events[0]) is None
    assert state.duplicates == 1
    assert len(state.snapshot().observations) == 2
