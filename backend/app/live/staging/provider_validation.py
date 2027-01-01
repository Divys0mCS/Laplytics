"""Private operator validation of an explicitly authorized current session.

A reviewable report is a candidate for manual inspection, not verification of
the provider's rights, semantic completeness, race-duration reliability, or ML.
No raw records are persisted. The network entry point constructs the official
transport itself; simulated packets are evaluated separately.
"""
from datetime import datetime, timezone
import asyncio
from math import ceil

from app.live.access import SourceMode
from app.live.staging.config import StageConfig
from app.live.staging.evidence import EvidenceMonitor
from app.live.staging.lifecycle import run_stage
from app.live.staging.soak_source import SoakSpec, SyntheticSoak
from app.live.staging.state import StageState
from app.live.staging.operational import operational_status
from app.live.staging.session_review import MIN_SESSION_SECONDS, MAX_SESSION_SECONDS, observe_run
from app.live.staging.transport import OpenF1Transport

MIN_SECONDS = 120
MAX_SECONDS = 900
MIN_DRIVER_FRACTION = .8
MIN_FRESH_FRACTION = .9
MIN_FIELDS_FRACTION = .9
MAX_BAD_FRACTION = .01


def preflight(config: StageConfig, seconds: int, *, now=None, session_review=False):
    """Local configuration checks only. No connection or subscription is made."""
    low, high = (MIN_SESSION_SECONDS, MAX_SESSION_SECONDS) if session_review else (MIN_SECONDS, MAX_SECONDS)
    if config.mode != SourceMode.PROVIDER or type(seconds) is not int or not low <= seconds <= high:
        raise ValueError("Provider review duration outside allowed range")
    now = now or datetime.now(timezone.utc)
    config.require(now=now)
    remaining = (config.manifest.session.ends_at - now).total_seconds()
    if remaining < seconds:
        raise ValueError("Insufficient declared active-session time")
    return {
        "classification": "configuration_only",
        "ready_for_connection_attempt": True,
        "requested_seconds": seconds,
        "remaining_session_seconds": int(remaining),
        "expected_driver_count": len(config.manifest.drivers),
        "provider_connection_verified": False,
        "production_live_enabled": False,
        "real_ml_enabled": False,
    }


def ratio(numerator, denominator):
    return numerator / denominator if denominator else 0.0


def assess(report: dict, evidence: dict, transport: dict | None, requested_seconds: int, *, clock_confirmed: bool):
    """Conservative sample-review criteria, NOT provider SLAs or automatic approval."""
    topics = evidence["topics"]
    car, loc, pos, laps = (topics[key] for key in ("v1/car_data", "v1/location", "v1/position", "v1/laps"))
    accepted = sum(t["outcomes"]["accepted"] for t in topics.values())
    invalid = sum(t["outcomes"]["invalid"] for t in topics.values())
    bad = invalid + sum(t["outcomes"]["conflict"] for t in topics.values())
    received = sum(t["received"] for t in topics.values())
    def accepted_of(topic):
        return topic["outcomes"]["accepted"]
    transport = transport or {}
    def clean_transport():
        return bool(transport and transport["attempts"] > 0
                    and transport["subscription_confirmations"] == transport["attempts"]
                    and transport["connection_confirmations"] == transport["attempts"]
                    and not any(transport[key] for key in ("connection_rejections", "subscription_rejections",
                        "connection_failures", "connection_timeouts", "idle_timeouts", "unexpected_disconnects",
                        "overflow", "protocol_rejected")))
    def transport_accounting():
        return bool(transport and transport["callbacks"] == transport["enqueued"] + transport["overflow"]
                    + transport["protocol_rejected"] + transport["retained_ignored"]
                    and transport["enqueued"] == transport["dequeued"] + transport["discarded_on_close"]
                    and transport["dequeued"] == report["received"])
    checks = {
        "operator_clock_attested": clock_confirmed is True,
        "sample_window_elapsed": (report["status"] == "stopped" and report["stop_reason"] == "runtime_limit"
            and report["elapsed_seconds"] >= requested_seconds - 1),
        "confirmed_transport": clean_transport(),
        "transport_accounting": transport_accounting(),
        "no_observed_discontinuity": report["gap_count"] == evidence["gap_resets"] == 0,
        "packet_accounting": received == report["received"] and invalid == report["invalid"] and accepted > 0,
        "low_invalid_conflict_fraction": received > 0 and ratio(bad, received) <= MAX_BAD_FRACTION,
        "car_and_location_volume": min(accepted_of(car), accepted_of(loc)) >= 20,
        "fresh_common_driver_coverage": evidence["drivers_with_fresh_car_and_location"] >= ceil(
            evidence["expected_driver_count"] * MIN_DRIVER_FRACTION),
        "car_and_location_source_age": all(
            ratio(t["source_age"]["fresh"], accepted_of(t)) >= MIN_FRESH_FRACTION and not t["source_age"]["future"]
            for t in (car, loc)),
        "car_core_field_presence": all(ratio(car["accepted_field_presence"][name], accepted_of(car)) >= MIN_FIELDS_FRACTION
            for name in ("speed_kph", "throttle_pct", "brake_active", "gear", "rpm")),
        "position_report_observed": accepted_of(pos) > 0,
        "lap_duration_report_observed": laps["accepted_field_presence"]["duration_ms"] > 0,
    }
    return checks


def result_for(monitor, transport, requested_seconds, *, clock_confirmed):
    report = monitor.state.report.diagnostics()
    evidence = monitor.summary()
    checks = assess(report, evidence, transport, requested_seconds, clock_confirmed=clock_confirmed)
    is_provider = monitor.state.config.mode == SourceMode.PROVIDER
    return {
        "classification": "private_provider_sample" if is_provider else "synthetic_self_test",
        "assessment": ("reviewable_private_sample" if all(checks.values()) else "needs_review")
            if is_provider else "synthetic_only",
        "provider_connection_verified": False,
        "production_live_enabled": False,
        "real_ml_enabled": False,
        "requested_seconds": requested_seconds,
        "checks": checks,
        "stage": report,
        "transport": transport,
        "evidence": evidence,
        "limitations": [
            "Assessment is a local sample review, not authorization, SLA, loss guarantee or semantic verification.",
            "Receipt minus source time includes clocks and upstream delay; it is not network transit latency.",
            "Lap start is approximate; no clean-lap or actual-completion evidence is inferred.",
            "No raw provider records, identity lists, tokens or approval references are exported.",
        ],
    }


async def validate_provider(config: StageConfig, seconds: int, *, clock_confirmed: bool, session_review=False):
    if clock_confirmed is not True:
        raise ValueError("Confirm synchronized operator clock")
    preflight(config, seconds, session_review=session_review)
    transport = OpenF1Transport(config)
    monitor = EvidenceMonitor(StageState(config))
    # A bounded operator sample. No dashboard, DB, recording, or HTTP endpoint.
    run = run_stage(config, transport.packets, monitor.consume, monitor.clear_current,
                    monitor.state.report, max_seconds=seconds, max_retries=2)
    if session_review:
        coverage = await observe_run(run, lambda: operational_status(monitor.state)["ready_for_private_viewing"],
                                     seconds=seconds)
    else:
        await run
    result = result_for(monitor, transport.metrics.summary(), seconds, clock_confirmed=clock_confirmed)
    if session_review:
        passed = result["assessment"] == "reviewable_private_sample" and coverage["passed"]
        result.update(classification="private_provider_session",
                      assessment="reviewable_private_session" if passed else "needs_review",
                      operational_windows=coverage)
    return result


async def synthetic_self_test():
    source = SyntheticSoak(SoakSpec(seconds=75, drivers=4, hz=4, gaps=(30, 45)))
    monitor = EvidenceMonitor(StageState(source.config))
    await run_stage(source.config, source.packets, monitor.consume, monitor.clear_current,
                    monitor.state.report, sleep=lambda _: asyncio.sleep(0))
    result = result_for(monitor, None, source.spec.seconds, clock_confirmed=False)
    received = sum(t["received"] for t in result["evidence"]["topics"].values())
    outcomes = {key: sum(t["outcomes"][key] for t in result["evidence"]["topics"].values())
                for key in ("duplicate", "conflict", "stale", "invalid")}
    result["self_test_passed"] = (
        monitor.state.report.status == "completed" and received == source.emitted == monitor.state.report.received
        and outcomes == {"duplicate": source.injected_duplicates, "conflict": source.injected_conflicts,
                         "stale": source.injected_stale, "invalid": source.injected_invalid}
        and result["evidence"]["gap_resets"] == source.skipped_ticks == 2
        and result["assessment"] == "synthetic_only")
    return result
