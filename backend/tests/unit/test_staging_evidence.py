from datetime import timedelta
import json

import pytest

from app.live.access import SourceMode
from app.live.staging.config import StageConfig
from app.live.staging.evidence import EvidenceMonitor, AGE_SAMPLE_LIMIT
from app.live.staging.state import StageState
from app.live.staging.transport import Packet
from test_staging_config import stage_manifest


def packet(topic, observed, receipt=None, **values):
    row = {"driver_number": 11, "meeting_key": 7, "session_key": 42, "date": observed.isoformat()} | values
    return Packet(topic, json.dumps(row).encode(), receipt or observed)


def test_evidence_accounting_includes_zeroes_and_excludes_approximate_lap_start():
    manifest = stage_manifest("fixture:test")
    monitor = EvidenceMonitor(StageState(StageConfig(manifest, SourceMode.FIXTURE)))
    start = manifest.session.starts_at
    car = packet("v1/car_data", start, speed=0, throttle=0, brake=0, n_gear=0, rpm=0)
    monitor.consume(car)
    monitor.consume(car)
    monitor.consume(packet("v1/car_data", start, speed=50))
    monitor.consume(packet("v1/car_data", start + timedelta(seconds=2), speed=50))
    monitor.consume(packet("v1/car_data", start + timedelta(seconds=1), speed=50))
    monitor.consume(packet("v1/location", start, start + timedelta(seconds=1), x=0, y=0))
    monitor.consume(packet("v1/laps", start, lap_number=1, date_start=start.isoformat(), lap_duration=90, is_pit_out_lap=False))
    with pytest.raises(ValueError):
        monitor.consume(packet("v1/car_data", start, session_key=43, speed=10))
    with pytest.raises(ValueError):
        monitor.consume(Packet("private-unknown", b"{}", start))
    monitor.clear_current()
    result = monitor.summary()
    car_summary = result["topics"]["v1/car_data"]
    assert car_summary["outcomes"] == {"accepted": 2, "duplicate": 1, "conflict": 1, "stale": 1, "invalid": 1}
    assert car_summary["accepted_field_presence"]["brake_active"] == 1
    assert car_summary["accepted_field_presence"]["speed_kph"] == 2
    assert result["topics"]["v1/laps"]["source_age"]["sample_count_last_1024"] == 0
    assert result["topics"]["v1/laps"]["accepted_field_presence"]["pit_out"] == 1
    assert result["drivers_with_fresh_car_and_location"] == 1
    assert result["gap_resets"] == 1 and not monitor.state.latest
    assert "private-unknown" not in str(result)
    assert "Test driver" not in str(result)


def test_source_age_signed_bounded_and_never_infers_lap_completion():
    manifest = stage_manifest("fixture:test")
    monitor = EvidenceMonitor(StageState(StageConfig(manifest, SourceMode.FIXTURE)))
    observed = manifest.session.starts_at
    for i in range(AGE_SAMPLE_LIMIT + 20):
        when = observed + timedelta(milliseconds=i)
        receipt = when + timedelta(seconds=20 if i % 2 else -1)
        monitor.consume(packet("v1/car_data", when, receipt, speed=20))
    result = monitor.summary()["topics"]["v1/car_data"]["source_age"]
    assert result["sample_count_last_1024"] == AGE_SAMPLE_LIMIT
    assert result["p95_ms_last_1024"] == 20000
    assert result["future"] == result["delayed"] == (AGE_SAMPLE_LIMIT + 20) // 2
    assert result["fresh"] == 0
