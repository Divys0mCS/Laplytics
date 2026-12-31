import asyncio
from datetime import timedelta

import pytest

from app.live.access import LiveAccessPolicy, SourceMode
from app.live.staging.config import StageConfig
from app.live.staging.provider_validation import assess, preflight, synthetic_self_test, validate_provider
from test_staging_config import stage_manifest


def test_preflight_is_configuration_only_and_respects_session_end():
    manifest = stage_manifest()
    config = StageConfig(manifest, SourceMode.PROVIDER, LiveAccessPolicy(True, "secret reference"), "secret token")
    result = preflight(config, 120, now=manifest.session.starts_at)
    assert result["ready_for_connection_attempt"] and not result["provider_connection_verified"]
    assert result["classification"] == "configuration_only"
    assert "secret" not in str(result) and "Test driver" not in str(result)
    for duration in (119, 901, True):
        with pytest.raises(ValueError):
            preflight(config, duration, now=manifest.session.starts_at)
    with pytest.raises(ValueError):
        preflight(config, 120, now=manifest.session.ends_at - timedelta(seconds=119))
    with pytest.raises(ValueError):
        preflight(StageConfig(stage_manifest("fixture:test"), SourceMode.FIXTURE), 120,
                  now=manifest.session.starts_at)


def test_synthetic_report_never_certifies_live_provider_and_keeps_coverage():
    result = asyncio.run(synthetic_self_test())
    assert result["self_test_passed"] and result["assessment"] == "synthetic_only"
    assert result["transport"] is None and not result["provider_connection_verified"]
    assert not result["production_live_enabled"] and not result["real_ml_enabled"]
    assert not result["checks"]["confirmed_transport"] and not result["checks"]["no_observed_discontinuity"]
    assert result["evidence"]["topics"]["v1/laps"]["accepted_field_presence"]["duration_ms"] > 0


def test_provider_attempt_requires_clock_confirmation_before_opening_transport(monkeypatch):
    def forbidden(_):
        pytest.fail("Transport opened before clock confirmation")
    monkeypatch.setattr("app.live.staging.provider_validation.OpenF1Transport", forbidden)
    with pytest.raises(ValueError):
        asyncio.run(validate_provider(None, 120, clock_confirmed=False))


def test_assessment_cannot_pass_synthetic_traffic_even_if_transport_confirmed():
    result = asyncio.run(synthetic_self_test())
    report, evidence = result["stage"], result["evidence"]
    transport = dict.fromkeys(("connection_rejections", "subscription_rejections",
       "connection_failures", "connection_timeouts", "idle_timeouts", "unexpected_disconnects",
       "overflow", "protocol_rejected", "callbacks", "enqueued", "dequeued",
       "discarded_on_close", "retained_ignored"), 0)
    transport.update(attempts=1, connection_confirmations=1, subscription_confirmations=1)
    checks = assess(report, evidence, transport, 120, clock_confirmed=True)
    assert checks["confirmed_transport"] and not checks["transport_accounting"]
    assert not checks["sample_window_elapsed"] and not all(checks.values())


def test_review_thresholds_are_independent_and_conservative():
    # Fabricated aggregate counters: this tests the gate logic, not a live stream.
    result = asyncio.run(synthetic_self_test())
    evidence = result["evidence"]
    report = result["stage"]
    report.update(status="stopped", stop_reason="runtime_limit", elapsed_seconds=120, gap_count=0)
    evidence.update(gap_resets=0, drivers_with_fresh_car_and_location=4)
    for name in ("v1/car_data", "v1/location"):
        topic = evidence["topics"][name]
        topic["source_age"].update(fresh=topic["outcomes"]["accepted"], future=0)
    report["received"] = sum(t["received"] for t in evidence["topics"].values())
    transport = dict.fromkeys(("connection_rejections", "subscription_rejections",
        "connection_failures", "connection_timeouts", "idle_timeouts", "unexpected_disconnects",
        "overflow", "protocol_rejected", "retained_ignored", "discarded_on_close"), 0)
    transport.update(attempts=1, connection_confirmations=1, subscription_confirmations=1,
                     callbacks=report["received"], enqueued=report["received"], dequeued=report["received"])
    assert all(assess(report, evidence, transport, 120, clock_confirmed=True).values())
    evidence["topics"]["v1/car_data"]["source_age"]["future"] = 1
    checks = assess(report, evidence, transport, 120, clock_confirmed=True)
    assert not checks["car_and_location_source_age"]
    assert checks["confirmed_transport"] and checks["transport_accounting"]
