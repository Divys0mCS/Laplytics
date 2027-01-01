"""Release candidate evidence matrix. Never authorizes a live deployment."""
from datetime import datetime, timedelta, timezone

from app.live.staging.provider_validation import assess, MIN_SECONDS, MAX_SECONDS
from app.live.staging.session_review import MIN_SESSION_SECONDS, MAX_SESSION_SECONDS, INTERVAL
from math import isfinite
from app.ops.release_evidence import HEX64, KINDS, verify, revision, timestamp

def all_true(checks, expected):
    return isinstance(checks, dict) and set(checks) == expected and all(v is True for v in checks.values())


def finite(value, low=0, high=None):
    return (type(value) in (int, float) and isfinite(value) and value >= low
            and (high is None or value <= high))


def count(value, minimum):
    return type(value) is int and value >= minimum


HOST_CHECKS = frozenset({"complete_run", "observed_span_at_least_24h", "consistent_probe_cadence",
    "consistent_clock", "healthy_sample_fraction_at_least_99_5pct",
    "no_more_than_two_consecutive_unhealthy", "starts_and_ends_healthy"})
WINDOW_CHECKS = frozenset({"all_scheduled_observations_present", "current_coverage_at_least_90pct",
                            "no_more_than_three_consecutive_unready"})


def provider_checks(report, kind, created):
    checks = dict.fromkeys(("private_provider_classification", "bounded_active_run",
                            "source_quality", "operational_windows", "no_activation"), False)
    try:
        sustained = kind == "provider_session"
        label = "session" if sustained else "sample"
        evidence, stage, transport = (report[k] for k in ("evidence", "stage", "transport"))
        checks["private_provider_classification"] = report["classification"] == "private_provider_"+label \
            and report["assessment"] == "reviewable_private_"+label and evidence["classification"] == "provider"
        seconds = report["requested_seconds"]
        low, high = (MIN_SESSION_SECONDS, MAX_SESSION_SECONDS) if sustained else (MIN_SECONDS, MAX_SECONDS)
        context = report["run_context"]
        start, end, declared_start, declared_end = (timestamp(context[k]) for k in
            ("started_at", "ended_at", "declared_start", "declared_end"))
        span = (end-start).total_seconds()
        checks["bounded_active_run"] = (
            type(seconds) is int and low <= seconds <= high and declared_start <= start <= end <= created
            and start+timedelta(seconds=seconds) <= declared_end
            and end <= declared_end+timedelta(seconds=15) and seconds-1 <= span <= seconds+30
            and finite(stage["elapsed_seconds"], seconds-1, seconds+30)
            and isinstance(context["manifest_sha256"], str) and HEX64.fullmatch(context["manifest_sha256"]) is not None)
        observed = assess(stage, evidence, transport, seconds,
                          clock_confirmed=report["checks"]["operator_clock_attested"] is True)
        checks["source_quality"] = all_true(report["checks"], set(observed)) and all(v is True for v in observed.values())
        if sustained:
            windows = report["operational_windows"]
            expected = (seconds-1)//INTERVAL
            ready = windows["ready_windows"]
            checks["operational_windows"] = (
                windows["interval_seconds"] == INTERVAL and windows["expected_windows"] == expected
                and windows["observed_windows"] == expected and windows["missing_windows"] == 0
                and count(ready, 0) and ready <= expected and finite(windows["ready_fraction"], .9, 1)
                and abs(windows["ready_fraction"]-ready/max(1, expected)) < 1e-9
                and count(windows["max_consecutive_unready"], 0) and windows["max_consecutive_unready"] <= 3
                and windows["passed"] is True and all_true(windows["checks"], WINDOW_CHECKS))
        else:
            checks["operational_windows"] = True  # not required in the short sample
        checks["no_activation"] = all(report[k] is False for k in
            ("provider_connection_verified", "production_live_enabled", "real_ml_enabled"))
    except (KeyError, ValueError, TypeError, AttributeError, OverflowError, ZeroDivisionError):
        pass
    return checks


def host_checks(report, created):
    checks = dict.fromkeys(("host_observation_classification", "duration_and_health", "log_binding", "no_activation"), False)
    try:
        checks["host_observation_classification"] = (report["classification"] == "local_host_observation"
            and report["assessment"] == "reviewable_host_observation" and all_true(report["checks"], HOST_CHECKS))
        span = report["observed_span_seconds"]
        samples, healthy = report["observed_samples"], report["healthy_samples"]
        end, start = timestamp(report["ended_at"]), timestamp(report["started_at"])
        interval = report["interval_seconds"]
        checks["duration_and_health"] = (finite(span, 86400, 270000)
            and count(samples, 2) and samples <= 3600 and count(healthy, 0) and healthy <= samples
            and type(interval) is int and 2 <= interval <= 60 and span >= (samples-1)*(interval-1)
            and span <= (samples-1)*(interval+14)
            and finite(report["healthy_sample_fraction"], .995, 1)
            and abs(report["healthy_sample_fraction"] - healthy/samples) < 1e-9
            and count(report["longest_unhealthy_streak"], 0) and report["longest_unhealthy_streak"] <= 2
            and start <= end <= created and abs((end-start).total_seconds()-span) <= 5)
        checks["log_binding"] = isinstance(report["observation_log_sha256"], str) and HEX64.fullmatch(report["observation_log_sha256"]) is not None
        checks["no_activation"] = report["always_on_host_verified"] is False and report["production_deployment_approved"] is False
    except (KeyError, TypeError, ValueError, OverflowError):
        pass
    return checks


def review(release_revision, envelopes, *, now=None):
    revision(release_revision)
    now = now or datetime.now(timezone.utc)
    results, reports = {}, {}
    for kind in sorted(KINDS):
        envelope = envelopes.get(kind)
        if envelope is None:
            results[kind] = {"status": "missing", "checks": {}}
            continue
        try:
            report = verify(envelope, kind, release_revision, now=now)
            created = timestamp(envelope["created_at"])
            checks = (provider_checks(report, kind, created) if kind.startswith("provider_")
                      else host_checks(report, created))
            results[kind] = {"status": "reviewable" if all(v is True for v in checks.values()) else "blocked",
                             "checks": checks}
            reports[kind] = report
        except (ValueError, TypeError, KeyError, OverflowError, RecursionError):
            results[kind] = {"status": "invalid", "checks": {}}
    same_session = False
    if all(results[k]["status"] == "reviewable" for k in ("provider_sample", "provider_session")):
        sample, session = (reports[k]["run_context"] for k in ("provider_sample", "provider_session"))
        same_session = (sample["manifest_sha256"] == session["manifest_sha256"]
            and timestamp(sample["ended_at"]) <= timestamp(session["started_at"]))
    reviewable = all(r["status"] == "reviewable" for r in results.values()) and same_session
    return {"classification": "local_release_evidence_review", "release_revision": release_revision,
            "assessment": "candidate_for_independent_review" if reviewable else "blocked_pending_evidence",
            "evidence": results, "sample_and_session_scope_match": same_session,
            "independent_semantic_and_rights_review_required": True,
            "provider_connection_verified": False, "actual_race_accuracy_verified": False,
            "always_on_host_verified": False,
            "production_live_enabled": False,
            "release_approved": False}
