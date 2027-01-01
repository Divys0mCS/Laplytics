from datetime import datetime, timedelta, timezone
import json

import pytest

from app.ops.host_evidence import evaluate_rows, evaluate_file
from scripts.monitor_service import main

REV = "b"*40


def rows(n=1441):
    """Fabricated unit-test records only; never exposed as a host result."""
    start = datetime(2027, 1, 1, tzinfo=timezone.utc)
    result = []
    for index in range(n):
        result.append({"service":"historical", "status":"healthy", "reason":"historical_ready",
                       "duration_ms":10, "timestamp":(start+timedelta(seconds=index*60)).isoformat(),
                       "sample":index+1, "transition":"none", "classification":"local_host_observation",
                       "release_revision":REV, "run_id":"00000000-0000-4000-8000-000000000000",
                       "requested_samples":n, "interval_seconds":60, "elapsed_ms":index*60000+10})
    return result


def test_complete_24h_math_only():
    result = evaluate_rows(rows(), REV)
    assert result["assessment"] == "reviewable_host_observation"
    assert result["observed_span_seconds"] == 86400
    assert not result["always_on_host_verified"] and not result["production_deployment_approved"]


def test_short_and_truncated_observation_rejected_for_review():
    assert evaluate_rows(rows(100), REV)["assessment"] == "needs_review"
    assert not evaluate_rows(rows()[:-1], REV)["checks"]["complete_run"]


def test_gaps_clock_jumps_outage_streak_and_revision():
    data = rows()
    for row in data[50:53]:
        row.update(status="unavailable", reason="unreachable")
    data[-1]["elapsed_ms"] += 10000
    result = evaluate_rows(data, REV)
    assert not result["checks"]["no_more_than_two_consecutive_unhealthy"]
    assert not result["checks"]["consistent_probe_cadence"] and not result["checks"]["consistent_clock"]
    data[4]["release_revision"] = "a"*40
    with pytest.raises(ValueError):
        evaluate_rows(data, REV)


def test_duplicate_json_keys_rejected(tmp_path):
    path = tmp_path/"private.jsonl"
    path.write_text('{"sample":1,"sample":2}\n')
    with pytest.raises(ValueError):
        evaluate_file(path, REV)


def test_host_monitor_rejects_stage_evidence():
    with pytest.raises(SystemExit) as exc:
        main(["--service","stage","--release-revision",REV])
    assert exc.value.code == 2
