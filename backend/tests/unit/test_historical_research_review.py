import json

import pytest

from app.prediction.historical.research_fixture import research_demo
from app.prediction.historical.research_review import full_review
from scripts import review_historical_pace as cli
from test_historical_pace_dataset import sample


def test_complete_fixture_review_has_no_real_activation_even_when_gates_pass():
    data = research_demo()
    report = full_review(data)
    assert report["classification"] == "test_fixture"
    assert report["assessment"] == "synthetic_only"
    assert not report["real_model_approved"] and not report["production_predictions_enabled"]
    assert report["input_audit"]["event_count"] == 30 and report["input_audit"]["lap_report_count"] == 3840
    assert report["phase6_report"]["partition_event_counts"] == [18, 6, 6]
    holdout = report["batch"]["partitions"]["holdout"]
    assert holdout["scored_events"] == 6
    assert holdout["paired_event_comparisons"]["recent_mean"]["event_bootstrap_95pct"]["event_count"] == 6
    assert report["shadow"]["forecast_accounting_passed"] and report["shadow"]["scored"] > 0
    assert "synthetic_fixture_not_real_validation" in report["readiness"]["blockers"]
    assert "fixture:phase10-review" not in json.dumps(report)


def test_insufficient_corpus_never_trains():
    report = full_review(sample())
    assert not report["input_audit"]["local_training_prerequisites_passed"]
    assert report["batch"] is None and report["shadow"] is None and not report["review_gate_passed"]


def test_self_test_cli_does_not_read_private_input(monkeypatch, capsys):
    def forbidden(*args, **kwargs):
        pytest.fail("Private file was read from synthetic self-test")
    monkeypatch.setattr(cli, "load_private", forbidden)
    assert cli.main(["--self-test"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["self_test_passed"] and report["assessment"] == "synthetic_only"


def test_real_review_rejects_fixture_and_authorization_absence(tmp_path, capsys):
    path = tmp_path / "private-fixture.json"
    path.write_text(research_demo().model_dump_json())
    for argv in (["--data", str(path)], ["--data", str(path), "--confirm-private-authorization"]):
        with pytest.raises(SystemExit) as exc:
            cli.main(argv)
        assert exc.value.code == 2
        assert "fixture:phase10-review" not in capsys.readouterr().err
