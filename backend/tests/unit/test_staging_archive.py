"""Fictional records test archive mechanics only (not actual provider validation)."""
from datetime import datetime, timedelta, timezone
import json

import pytest

from app.live.access import SourceMode
from app.live.staging.config import REPLAY_SOURCE, StageConfig, replay_config
from app.live.staging.archive import load_archive
from scripts.prepare_replay_manifest import prepare


@pytest.fixture
def replay_files(tmp_path):
    start = datetime(2025, 1, 1, tzinfo=timezone.utc)
    end = start + timedelta(hours=1)
    manifest = prepare([dict(session_key=42, meeting_key=7, session_name="Fictional test",
                            date_start=start.isoformat(), date_end=end.isoformat())],
                       [dict(session_key=42, driver_number=11, full_name="Example Driver")], 42)
    file = tmp_path / "manifest.json"
    file.write_text(manifest.model_dump_json())
    config = replay_config(file, confirm_private_authorization=True,
                           env={"LAPLYTICS_REPLAY_APPROVAL_REFERENCE": "test only"})
    row = dict(session_key=42, meeting_key=7, driver_number=11, date=start.isoformat())
    car = tmp_path / "car.json"
    location = tmp_path / "location.json"
    car.write_text(json.dumps([dict(row, speed=200, throttle=100, brake=0, n_gear=6, rpm=10000),
                              dict(row, date=(start + timedelta(seconds=2)).isoformat(), speed=210)]))
    location.write_text(json.dumps([dict(row, date=(start + timedelta(seconds=1)).isoformat(), x=10, y=20)]))
    return config, file, car, location


def test_archive_is_ordered_and_never_fabricates_availability(replay_files):
    config, _, car, loc = replay_files
    packets = load_archive(config, car_data=car, location=loc)
    assert [p.topic for p in packets] == ["v1/car_data", "v1/location", "v1/car_data"]
    assert packets[0].observed_at.year == 2025
    assert "payload" not in repr(packets[0])
    assert len(packets) == 3


def test_replay_requires_reference_completed_scope_no_token(replay_files):
    config, file, *_ = replay_files
    with pytest.raises(ValueError):
        replay_config(file, confirm_private_authorization=False)
    with pytest.raises(ValueError):
        replay_config(file, confirm_private_authorization=True, env={})
    with pytest.raises(ValueError):
        config.require(now=config.manifest.session.ends_at + timedelta(minutes=29))
    config.require(now=config.manifest.session.ends_at + timedelta(minutes=30))
    with pytest.raises(ValueError):
        StageConfig(config.manifest, SourceMode.REPLAY, config.policy, token="not-used").require()
    assert config.manifest.session.source == REPLAY_SOURCE


@pytest.mark.parametrize("replacement", [
    "[]", "{}", "[null]", '[{"speed":NaN}]', '[{"speed":1,"speed":2}]',
    '[{"session_key":43,"meeting_key":7,"driver_number":11}]',
])
def test_archive_rejects_malformed_or_wrong_scope(replay_files, replacement):
    config, _, car, loc = replay_files
    car.write_text(replacement)
    with pytest.raises(ValueError):
        load_archive(config, car_data=car, location=loc)


def test_archive_resource_limits(replay_files, monkeypatch):
    config, _, car, loc = replay_files
    from app.live.staging import archive
    monkeypatch.setattr(archive, "MAX_ARCHIVE_BYTES", 10)
    with pytest.raises(ValueError):
        load_archive(config, car_data=car, location=loc)
    monkeypatch.setattr(archive, "MAX_ARCHIVE_BYTES", 100000)
    monkeypatch.setattr(archive, "MAX_ARCHIVE_ROWS", 2)
    with pytest.raises(ValueError):
        load_archive(config, car_data=car, location=loc)
    monkeypatch.setattr(archive, "MAX_ARCHIVE_ROWS", 10)
    monkeypatch.setattr(archive, "MAX_ARCHIVE_SPAN_SECONDS", 1)
    with pytest.raises(ValueError):
        load_archive(config, car_data=car, location=loc)
