from uuid import uuid4

import pytest
from app.live.access import LiveAccessPolicy, SourceMode
from app.live.normalization import normalize_record
from app.live.replay import FIXTURE_PATH, load_replay
from app.live.stream_contract import Cursor, ObservationFrame, SnapshotFrame, STREAM_FRAME


@pytest.fixture
def stream_data():
    source = load_replay(FIXTURE_PATH, mode=SourceMode.FIXTURE,
                         policy=LiveAccessPolicy(), session_key=1, speed=0)
    obs = normalize_record(source.records[0], source.manifest)
    scope = dict(source=obs.source, session_key=obs.session_key, mode=source.mode)
    cursor = Cursor(epoch=uuid4(), sequence=1)
    frame = ObservationFrame(**scope, cursor=cursor, observation=obs)
    return source.manifest, scope, frame


def test_round_trip(stream_data):
    manifest, scope, frame = stream_data
    snapshot = SnapshotFrame(**scope, manifest=manifest, cursor=frame.cursor,
                             status="running", observations=[frame])
    assert STREAM_FRAME.validate_json(snapshot.model_dump_json()) == snapshot
    assert snapshot.model_dump(mode="json")["mode"] == "fixture"


@pytest.mark.parametrize("override", [{"version": 2}, {"session_key": 2}, {"source": "other"}])
def test_frame_rejects_incompatible_scope(stream_data, override):
    _, scope, frame = stream_data
    with pytest.raises(ValueError):
        ObservationFrame(**(scope | override), cursor=frame.cursor, observation=frame.observation)


def test_snapshot_rejects_duplicates_and_wrong_epoch(stream_data):
    manifest, scope, frame = stream_data
    with pytest.raises(ValueError):
        SnapshotFrame(**scope, manifest=manifest, cursor=frame.cursor,
                      status="running", observations=[frame, frame])
    with pytest.raises(ValueError):
        SnapshotFrame(**scope, manifest=manifest, cursor=Cursor(epoch=uuid4(), sequence=1),
                      status="running", observations=[frame])


@pytest.mark.parametrize("sequence", [-1, 2**53, True])
def test_cursor_bounds(sequence):
    with pytest.raises(ValueError):
        Cursor(epoch=uuid4(), sequence=sequence)
