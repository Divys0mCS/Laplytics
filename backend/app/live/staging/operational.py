"""Private-stage operational quality, not a provider validation or ML decision."""
from datetime import datetime, timezone
from math import ceil

from app.live.access import SourceMode


def current(observation, mode, now, *, replay_cursor=None):
    if observation is None:
        return False
    receipt_age = (now - observation.received_at).total_seconds()
    if not 0 <= receipt_age <= 5:
        return False
    # Replay delivery is local, not original provider receipt. Compare archive
    # timestamps to the latest delivered source timestamp, not today's clock.
    if mode == SourceMode.REPLAY:
        return replay_cursor is not None and 0 <= (replay_cursor - observation.observed_at).total_seconds() <= 10
    # Synthetic source timestamps are fictional; actual source time must not
    # be future-dated or stale even when it has a recent receipt.
    return mode == SourceMode.FIXTURE or 0 <= (now - observation.observed_at).total_seconds() <= 10


def operational_status(state, *, now=None):
    now = now or datetime.now(timezone.utc)
    config = state.config
    expected = len(config.manifest.driver_numbers)
    threshold = ceil(.8 * expected)
    fresh = 0
    complete = 0
    for driver in config.manifest.driver_numbers:
        car = state.latest.get((driver, "car_data"))
        location = state.latest.get((driver, "location"))
        if (current(car, config.mode, now, replay_cursor=state.replay_cursor)
            and current(location, config.mode, now, replay_cursor=state.replay_cursor)):
            fresh += 1
            if all(getattr(car.channels, field, None) is not None for field in
                   ("speed_kph", "throttle_pct", "brake_active", "gear", "rpm")):
                complete += 1
    status = state.report.status
    if status == "failed":
        reason = "failed"
    elif status in {"stopped", "completed"}:
        reason = "inactive"
    elif config.mode == SourceMode.PROVIDER and not (
        config.manifest.session.starts_at <= now <= config.manifest.session.ends_at
    ):
        reason = "outside_session"
    elif status in {"connecting", "retrying", "idle"}:
        reason = "awaiting_stream"
    elif status != "streaming" or not expected or fresh < threshold:
        reason = "insufficient_current_coverage"
    elif complete < threshold:
        reason = "incomplete_car_channels"
    else:
        reason = "current_observations"
    return {
        "classification": {SourceMode.FIXTURE: "synthetic_only", SourceMode.PROVIDER: "private_provider_scope",
                           SourceMode.REPLAY: "private_historical_replay"}[config.mode],
        "ready_for_private_viewing": reason == "current_observations",
        "reason": reason,
        "expected_drivers": expected, "required_drivers": threshold,
        "fresh_car_and_location_drivers": fresh, "complete_car_drivers": complete,
        "provider_connection_verified": False, "production_live_enabled": False, "real_ml_enabled": False,
    }
