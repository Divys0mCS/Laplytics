import json

import pytest

from app.historical.batch_acceptance import verify_batch
from app.historical.batch_import import prepare_batch
from scripts import verify_history_batch
from tests.fixtures.history_batch_files import mixed, weekend
from tests.fixtures.processed_lap_files import ENV, fixture, write


def test_disposable_mixed_batch_verifies_round_trip_and_idempotence(tmp_path):
    mixed(tmp_path)
    batch = prepare_batch(tmp_path, "plan.json", confirm_private_authorization=True, env=ENV)
    result = verify_batch(batch)
    assert result["passed"] and result["repeat_import_unchanged"]
    assert not result["configured_database_used"] and not result["public_release_approved"]
    assert not result["raw_telemetry_available"]
    assert result["checks"]["weekend_details"] == 2
    assert result["checks"]["processed_comparisons"] == 2
    assert result["checks"]["round_trip_rows"] == 12
    assert result["batch"]["weekend"]["seasons"] == [2025, 2026]


def test_within_session_comparison_and_pagination(tmp_path):
    file = fixture(tmp_path / "session")
    for year in range(2020, 2026):
        weekend(tmp_path / "csv", season=year)
    write(tmp_path / "plan.json", {"version": 1, "weekend": [{"directory": "csv"}],
        "processed": [{"directory": "session", "laps": ["AAA:1", "BBB:2"]}]})
    batch = prepare_batch(tmp_path, "plan.json", confirm_private_authorization=True, env=ENV)
    report = verify_batch(batch)
    assert report["checks"]["metadata_pages"] == 4
    assert report["checks"]["weekend_details"] == 6
    assert report["checks"]["processed_comparisons"] == 2


def test_private_cli_reports_excluded_telemetry_and_requires_approval(tmp_path, monkeypatch, capsys):
    weekend(tmp_path)
    (tmp_path / "2025-Fictional GP-Race-Tel.csv").write_text('""\n', encoding="utf8")
    write(tmp_path/"plan.json", {"version": 1, "weekend": [{"directory": "."}]})
    monkeypatch.setenv("LAPLYTICS_REPLAY_APPROVAL_REFERENCE", ENV["LAPLYTICS_REPLAY_APPROVAL_REFERENCE"])
    args = ["--root", str(tmp_path), "--plan", "plan.json"]
    with pytest.raises(SystemExit) as denied:
        verify_history_batch.main(args)
    assert denied.value.code == 2
    assert verify_history_batch.main(args + ["--confirm-private-authorization"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["batch"]["excluded_empty_telemetry_files"] == 1
    assert not report["batch"]["raw_telemetry_available"]
    assert str(tmp_path) not in json.dumps(report)
