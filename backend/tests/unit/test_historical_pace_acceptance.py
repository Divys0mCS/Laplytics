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
