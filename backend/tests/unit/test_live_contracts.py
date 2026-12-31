from datetime import datetime, timedelta, timezone
import pytest
from pydantic import ValidationError
from app.live.contracts import LiveObservation

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


def observation(**overrides):
    return LiveObservation.model_validate(dict(source="fixture", session_key=1,
        driver_number=44, observed_at=NOW, received_at=NOW,
        channels={"kind": "car_data", "speed_kph": 0, "brake_active": False}) | overrides)


def test_zero_false_and_missing_are_distinct():
    event = observation()
    assert event.channels.speed_kph == 0
    assert event.channels.brake_active is False
    assert event.channels.throttle_pct is None
    assert LiveObservation.model_validate_json(event.model_dump_json()) == event


def test_identity_independent_of_receipt_time_and_timezone():
    other = NOW.astimezone(timezone(timedelta(hours=5, minutes=30)))
    assert observation().record_id == observation(observed_at=other, received_at=NOW+timedelta(seconds=5)).record_id
    assert observation(driver_number=5).record_id != observation().record_id
    assert observation(channels={"kind":"location", "frame":"raw", "x":0,"y":0}).record_id != observation().record_id


@pytest.mark.parametrize("overrides", [
    {"observed_at": datetime(2026, 1, 1)}, {"session_key": True},
    {"channels": {"kind":"car_data"}}, {"channels": {"kind":"car_data","speed_kph":float('inf')}},
    {"channels": {"kind":"car_data","throttle_pct":101}},
    {"channels": {"kind":"location","frame":"raw","x":0,"y":float('nan')}},
])
def test_invalid_event_rejected(overrides):
    with pytest.raises(ValidationError):
        observation(**overrides)
