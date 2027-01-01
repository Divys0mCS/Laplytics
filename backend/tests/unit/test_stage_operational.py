from datetime import timedelta
from dataclasses import replace

from app.live.access import LiveAccessPolicy, SourceMode
from app.live.staging.config import StageConfig
from app.live.staging.operational import operational_status
from app.live.staging.state import StageState
from test_staging_config import stage_manifest
from test_staging_normalization import packet


def simulated(mode=SourceMode.FIXTURE):
    manifest = stage_manifest("fixture:test" if mode == SourceMode.FIXTURE else "openf1:live-v1")
    state = StageState(StageConfig(manifest, mode, LiveAccessPolicy(provider_approved=True,
                       approval_reference="test-only declaration"), token="test" if mode == SourceMode.PROVIDER else ""))
    state.report.status = "streaming"
    now = manifest.session.starts_at + timedelta(minutes=5)
    car = packet("v1/car_data", date=now.isoformat(), speed=0, throttle=0, brake=0, n_gear=0, rpm=0)
    loc = packet("v1/location", date=now.isoformat(), x=0, y=0)
    return state, now, car, loc


def test_complete_fresh_pair_not_just_packet_activity():
    state, now, car, loc = simulated()
    state.consume(car)
    assert not operational_status(state, now=now)["ready_for_private_viewing"]
    state.consume(loc)
    status = operational_status(state, now=now)
    assert status["ready_for_private_viewing"] and status["complete_car_drivers"] == 1
    assert status["classification"] == "synthetic_only"
    assert not any(status[k] for k in ("production_live_enabled", "provider_connection_verified", "real_ml_enabled"))
    state.consume(replace(car, received_at=now+timedelta(seconds=6)))
    assert not operational_status(state, now=now+timedelta(seconds=6))["ready_for_private_viewing"]
    state.clear_current()
    assert operational_status(state, now=now)["fresh_car_and_location_drivers"] == 0


def test_partial_car_future_source_and_terminal_status_fail():
    state, now, car, loc = simulated(SourceMode.PROVIDER)
    state.consume(packet("v1/car_data", date=now.isoformat(), speed=210))
    state.consume(loc)
    assert operational_status(state, now=now)["reason"] == "incomplete_car_channels"
    future = now + timedelta(seconds=1)
    state.consume(packet("v1/car_data", date=future.isoformat(), speed=220, throttle=50, brake=0, n_gear=4, rpm=5000))
    assert operational_status(state, now=now)["reason"] == "insufficient_current_coverage"
    assert operational_status(state, now=future)["ready_for_private_viewing"]
    state.report.status = "completed"
    assert operational_status(state, now=future)["reason"] == "inactive"


def test_recovery_and_outside_declared_session_are_not_ready():
    state, now, car, loc = simulated(SourceMode.PROVIDER)
    state.consume(car)
    state.consume(loc)
    state.report.status = "retrying"
    assert operational_status(state, now=now)["reason"] == "awaiting_stream"
    state.report.status = "streaming"
    assert operational_status(state, now=state.config.manifest.session.ends_at+timedelta(seconds=1))["reason"] == "outside_session"
