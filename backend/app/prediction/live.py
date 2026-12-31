"""Read-only inference from the bounded authoritative synthetic stream log."""
from app.live.dashboard_fixture import SOURCE, SESSION_KEY
from app.prediction.inference import forecast, packaged_model


def live_prediction(state, driver: int, completed_laps: int, epoch) -> dict:
    base = {"mode": "fixture", "session_key": SESSION_KEY, "driver_number": driver,
            "epoch": str(epoch), "completed_laps": completed_laps}

    def unavailable(reason):
        return base | {"status": "unavailable", "reason": reason}

    if state.scope["source"] != SOURCE or state.scope["session_key"] != SESSION_KEY:
        return unavailable("unsupported_source")
    if state.status!="running" or state.epoch!=epoch:
        return unavailable("stream_not_current")
    snapshot = state.snapshot()
    latest = next((f.observation for f in snapshot.observations
                   if f.observation.driver_number==driver and f.observation.channels.kind=="timing"),None)
    if latest is None or completed_laps < 1 or latest.channels.completed_laps!=completed_laps:
        return unavailable("waiting_for_completed_lap")
    first = max(1, completed_laps-2)
    times = {}
    for frame in state.history:
        obs = frame.observation
        c = obs.channels
        if obs.driver_number!=driver or c.kind!="timing" or obs.observed_at>latest.observed_at:
            continue
        if first<=c.completed_laps<=completed_laps and c.last_lap_ms is not None:
            if c.completed_laps in times and times[c.completed_laps]!=c.last_lap_ms:
                return unavailable("conflicting_lap_times")
            times[c.completed_laps]=c.last_lap_ms
    if (latest.channels.last_lap_ms is None or times.get(completed_laps)!=latest.channels.last_lap_ms
        or any(lap not in times for lap in range(first,completed_laps+1))):
        return unavailable("incomplete_lap_history")
    try:
        result = forecast([times[lap] for lap in range(first,completed_laps+1)], packaged_model())
    except (ValueError, OSError):
        return unavailable("model_or_domain_unavailable")
    return base | result | {"status":"ready", "target_lap":completed_laps+1,
                            "observed_at": latest.observed_at.isoformat()}
