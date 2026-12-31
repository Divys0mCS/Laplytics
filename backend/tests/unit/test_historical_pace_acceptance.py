from app.prediction.historical.analysis import breakdown
from app.prediction.historical.model import qualify
from app.prediction.historical.readiness import readiness
from app.prediction.historical.shadow import replay_holdout
from test_historical_pace_features import research_fixture


def test_complete_research_chain_keeps_fixture_never_production():
    data=research_fixture()
    result=qualify(data)
    shadow=replay_holdout(data,result)
    diagnostics=breakdown(data,result)
    assert result.report["classification"]=="test_fixture"
    assert shadow["scored"]>0
    assert diagnostics["by_session_type"]["race"]["eligible"]>0
    assert not readiness(result,shadow)["production_ready"]
    assert result.report["production_approved"] is False


def test_private_research_directories_are_excluded_from_packaging():
    from pathlib import Path
    backend=Path(__file__).resolve().parents[2]
    docker=(backend/".dockerignore").read_text().splitlines()
    git=(backend.parent/".gitignore").read_text().splitlines()
    assert "data/private/" in docker and "**/private-research/" in docker
    assert "**/data/private/" in git and "**/private-research/" in git


def test_cli_aggregate_output_does_not_expose_raw_research_records(monkeypatch,capsys):
    import json
    from scripts import evaluate_historical_pace as cli
    data=research_fixture()
    # Mock authorized loader boundary; retain original fictional classification.
    monkeypatch.setattr(cli,"load_private",lambda *a,**k:(data,"a"*64))
    assert cli.main(["--data","fixture.json","--confirm-private-authorization"])==0
    output=capsys.readouterr().out
    parsed=json.loads(output)
    assert parsed["classification"]=="test_fixture"
    assert not parsed["readiness"]["production_ready"]
    assert "driver_number" not in output and "authorization_reference" not in output
    assert "fixture:research" not in output and "completed_at" not in output
