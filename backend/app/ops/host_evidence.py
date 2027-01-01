"""Review a finite, revision-bound historical host probe log (not an uptime SLA)."""
from hashlib import sha256
from pathlib import Path
from uuid import UUID
from math import ceil

from app.ops.release_evidence import MAX_BYTES, parse_json, revision, timestamp

MIN_SPAN_MS = 86400 * 1000
MAX_SAMPLES = 3600
FIELDS = {"service", "status", "reason", "duration_ms", "timestamp", "sample", "transition",
          "classification", "release_revision", "run_id", "requested_samples", "interval_seconds", "elapsed_ms"}
REASONS = {"healthy": {"historical_ready"}, "degraded": {"liveness_not_ok", "database_not_ready"},
           "unavailable": {"http_error", "unreachable", "invalid_response"}}


def integer(value, low, high):
    return type(value) is int and low <= value <= high


def evaluate_rows(rows, release_revision):
    revision(release_revision)
    if not 2 <= len(rows) <= MAX_SAMPLES:
        raise ValueError("Incomplete or excessive observation log")
    ref = rows[0]
    if not isinstance(ref, dict):
        raise ValueError("Invalid host record")
    run = ref.get("run_id")
    try:
        valid_uuid = isinstance(run, str) and str(UUID(run)) == run
    except ValueError:
        valid_uuid = False
    requested, interval = ref.get("requested_samples"), ref.get("interval_seconds")
    if not valid_uuid or not integer(requested, 2, MAX_SAMPLES) or not integer(interval, 2, 60):
        raise ValueError("Invalid run identity or cadence")
    first_wall = timestamp(ref.get("timestamp"))
    previous_wall = first_wall
    first_elapsed = ref.get("elapsed_ms")
    if not integer(first_elapsed, 0, 12000):
        raise ValueError("Invalid initial probe")
    previous_elapsed = first_elapsed
    healthy = streak = longest = 0
    durations = []
    cadence_ok = True
    clock_ok = True
    for index, row in enumerate(rows, 1):
        if (not isinstance(row, dict) or set(row) != FIELDS or row["classification"] != "local_host_observation"
            or row["release_revision"] != release_revision or row["run_id"] != run
            or row["service"] != "historical" or row["requested_samples"] != requested
            or row["interval_seconds"] != interval or type(row["sample"]) is not int or row["sample"] != index
            or row["transition"] not in {"none", "alert", "recovered"}
            or not integer(row["duration_ms"], 0, 12000)
            or not integer(row["elapsed_ms"], 0, 3600 * 75 * 1000)
            or row["status"] not in REASONS or row["reason"] not in REASONS[row["status"]]):
            raise ValueError("Invalid or mixed host observation record")
        wall = timestamp(row["timestamp"])
        elapsed = row["elapsed_ms"]
        if index > 1:
            delta = elapsed - previous_elapsed
            wall_delta = (wall - previous_wall).total_seconds() * 1000
            cadence_ok &= interval*1000-1000 <= delta <= interval*1000+row["duration_ms"]+2000
            clock_ok &= wall_delta > 0 and abs(wall_delta-delta) <= 5000
        clock_ok &= abs((wall-first_wall).total_seconds()*1000-(elapsed-first_elapsed)) <= 5000
        previous_wall, previous_elapsed = wall, elapsed
        durations.append(row["duration_ms"])
        if row["status"] == "healthy":
            healthy += 1
            streak = 0
        else:
            streak += 1
            longest = max(longest, streak)
    span = previous_elapsed - first_elapsed
    fraction = healthy / len(rows)
    checks = {"complete_run": len(rows) == requested, "observed_span_at_least_24h": span >= MIN_SPAN_MS,
              "consistent_probe_cadence": cadence_ok, "consistent_clock": clock_ok,
              "healthy_sample_fraction_at_least_99_5pct": fraction >= .995,
              "no_more_than_two_consecutive_unhealthy": longest <= 2,
              "starts_and_ends_healthy": rows[0]["status"] == rows[-1]["status"] == "healthy"}
    return {"classification": "local_host_observation",
            "assessment": "reviewable_host_observation" if all(checks.values()) else "needs_review",
            "checks": checks, "observed_samples": len(rows), "healthy_samples": healthy,
            "healthy_sample_fraction": fraction, "observed_span_seconds": span/1000,
            "interval_seconds": interval, "longest_unhealthy_streak": longest,
            "p95_probe_duration_ms": sorted(durations)[ceil(.95*len(durations))-1],
            "started_at": ref["timestamp"], "ended_at": rows[-1]["timestamp"],
            "always_on_host_verified": False, "production_deployment_approved": False}


def evaluate_file(path: Path, release_revision):
    with path.open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if not raw or len(raw) > MAX_BYTES:
        raise ValueError("Host observation file exceeds size limit")
    lines = raw.splitlines()
    if len(lines) > MAX_SAMPLES or any(not line or len(line) > 2048 for line in lines):
        raise ValueError("Invalid host observation line count or length")
    rows = [parse_json(line) for line in lines]
    return evaluate_rows(rows, release_revision) | {"observation_log_sha256": sha256(raw).hexdigest()}
