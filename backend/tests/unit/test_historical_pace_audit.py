from datetime import timedelta
import json

import pytest

from app.prediction.historical.audit import audit_dataset
from test_historical_pace_dataset import sample
from test_historical_pace_features import research_fixture


def test_fixture_readiness_does_not_claim_real_data_and_counts_partition_volume():
    data = research_fixture()
    report = audit_dataset(data)
    assert report["local_training_prerequisites_passed"]
    assert report["event_count"] == 20 and report["lap_report_count"] == 1920
    assert report["quality_counts"]["clean"] == 1920
    assert report["driver_session_groups"]["declared"] == report["driver_session_groups"]["with_reports"]
    assert report["chronology_diagnostics"]["report_delay_ms"]["p95"] == 1000
    assert report["partitions"]["train"]["eligible_examples"] == 1056
    assert not report["actual_data_rights_verified"] and not report["real_data_validation_completed"]
    assert "fixture:research" not in str(report) and "driver_number" not in str(report)


def test_incomplete_dataset_reports_blockers_instead_of_fitting():
    report = audit_dataset(sample())
    assert not report["local_training_prerequisites_passed"]
    assert report["partitions"] is None
    assert "insufficient_or_overlapping_event_windows" in report["blockers"]


def test_future_and_disagreement_are_explicit_and_never_repaired():
    data = research_fixture()
    first, second = data.laps[:2]
    changed = data.model_copy(update={"laps": (first, second.model_copy(update={"duration_ms": second.duration_ms + 2000}), *data.laps[2:])})
    report = audit_dataset(changed, now=data.sessions[0].starts_at)
    assert not report["local_training_prerequisites_passed"]
    assert "historical_window_not_completed" in report["blockers"]
    assert report["chronology_diagnostics"]["adjacent_duration_disagreements_over_1000ms"] == 1
    assert report["chronology_diagnostics"]["future_availability_times"] == len(data.laps)
    with pytest.raises(ValueError):
        audit_dataset(data, now=data.sessions[0].starts_at.replace(tzinfo=None))


def test_audit_only_cli_never_fits(monkeypatch, capsys):
    from scripts import evaluate_historical_pace as cli
    monkeypatch.setattr(cli, "load_private", lambda *a, **k: (sample(), "0" * 64))
    monkeypatch.setattr(cli, "qualify", lambda *_: pytest.fail("Model fit during audit"))
    assert cli.main(["--data", "private.json", "--confirm-private-authorization", "--audit-only"]) == 3
    report = json.loads(capsys.readouterr().out)
    assert report["dataset_sha256"] == "0" * 64
    assert not report["local_training_prerequisites_passed"]
