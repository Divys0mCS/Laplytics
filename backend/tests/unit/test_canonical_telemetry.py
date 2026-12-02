import pytest
from pydantic import ValidationError

from app.schemas.canonical_telemetry import TelemetrySample


def sample(**overrides):
    fields = {
        "session_id": 10,
        "driver_id": 44,
        "source": "fixture",
        "source_record_id": "driver-44:1000",
        "session_time_ms": 1000,
        "speed_kph": 0.0,
    }
    return TelemetrySample.model_validate(fields | overrides)


def test_preserves_zero_speed_and_binary_braking():
    result = sample(brake_active=True)
    assert result.speed_kph == 0
    assert result.brake_active is True
    assert result.brake_pct is None
    assert result.lap_id is None


def test_round_trips_historical_distance_sample():
    result = sample(session_time_ms=None, lap_id=7, distance_m=250)
    assert TelemetrySample.model_validate_json(result.model_dump_json()) == result


def test_accepts_position_only_observations():
    result = sample(speed_kph=None, position={"frame": "test-layout", "x_m": -10.0, "y_m": 0.0})
    assert result.position.frame == "test-layout"


@pytest.mark.parametrize(
    "overrides",
    [
        {"speed_kph": float("nan")},
        {"speed_kph": float("inf")},
        {"speed_kph": None},
        {"brake_pct": 101},
        {"distance_m": -1},
        {"session_time_ms": None},
        {"lap_elapsed_ms": 500},
        {"session_id": True},
        {"source_record_id": " "},
        {"position": {"frame": "test-layout", "x_m": 12}},
        {"unexpected_channel": 1},
    ],
)
def test_rejects_invalid_or_ambiguous_samples(overrides):
    with pytest.raises(ValidationError):
        sample(**overrides)
