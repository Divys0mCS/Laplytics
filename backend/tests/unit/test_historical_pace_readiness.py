import json

from app.prediction.historical.model import qualify
from app.prediction.historical.readiness import readiness
from app.prediction.historical.shadow import replay_holdout
from scripts.evaluate_historical_pace import main
from test_historical_pace_features import research_fixture


def test_readiness_is_never_production_approval():
    data=research_fixture()
    result=qualify(data)
    report=readiness(result,replay_holdout(data,result))
    assert not report["production_ready"] and not report["production_predictions_enabled"]
    assert "synthetic_fixture_not_real_validation" in report["blockers"]


def test_cli_fails_closed_with_no_dataset_or_fixture(tmp_path,capsys):
    assert main([])==2
    report=json.loads(capsys.readouterr().out)
    assert "authorized_historical_evaluation_missing" in report["blockers"]
    path=tmp_path/"private.json"
    path.write_text(research_fixture().model_dump_json())
    assert main(["--data",str(path)])==2
    assert main(["--data",str(path),"--confirm-private-authorization"])==2
    out=capsys.readouterr()
    assert not out.out and "fixture:research" not in out.err
