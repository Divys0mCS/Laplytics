from datetime import datetime, timezone

import pytest

from scripts.export_openf1_lap import normalize_lap


def test_normalizes_and_deduplicates_telemetry():
    start = datetime(2024, 7, 6, 14, tzinfo=timezone.utc)
    lap = {"date_start": start.isoformat(), "lap_duration": 90, "lap_number": 8}
    row = {"date": "2024-07-06T14:00:00.500Z", "speed": 190, "brake": 100,
           "throttle": 0, "n_gear": 5, "rpm": 9000}
    metadata, samples = normalize_lap(lap, [row, row], 9000, 1, 10, 44, 8)

    assert len(samples) == 1
    assert samples[0].lap_elapsed_ms == 500
    assert samples[0].speed_kph == 190
    assert samples[0].brake_active is True
    assert samples[0].brake_pct is None
    assert samples[0].distance_m is None
    assert metadata["trailing_gap_ms"] == 89500


def test_conflicting_duplicates_raise():
    lap = {"date_start": "2024-07-06T14:00:00Z", "lap_duration": 90, "lap_number": 8}
    row = {"date": "2024-07-06T14:00:01Z", "speed": 190}
    with pytest.raises(ValueError, match="Conflicting"):
        normalize_lap(lap, [row, row | {"speed": 180}], 9000, 1, 10, 44, 8)


def test_rejects_pit_out_lap():
    with pytest.raises(ValueError, match="pit-out"):
        normalize_lap({"is_pit_out_lap": True}, [], 9000, 1, 10, 44, 8)
