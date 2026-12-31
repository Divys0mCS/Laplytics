from dataclasses import replace

from app.prediction.historical.model import qualify
from app.prediction.historical.monitor import Monitor
from app.prediction.historical.shadow import ShadowDriver, replay_holdout
from test_historical_pace_features import research_fixture


def test_shadow_matches_offline_holdout_on_ordered_fixture():
    data=research_fixture()
    result=qualify(data)
    assert result.gate_passed
    shadow=replay_holdout(data,result)
    assert shadow["scored"]==result.report["holdout"]["eligible"]
    assert shadow["model_mae_ms"]==result.report["holdout"]["candidate"]["mae_ms"]
    assert shadow["monitor"]["latency_window_count"]<=512
    assert shadow["monitor"]["latency_p95_ms"]>=0


def test_batch_does_not_predict_already_received_lap_and_stale_never_regresses():
    data=research_fixture()
    result=qualify(data)
    monitor=Monitor()
    driver=ShadowDriver(result,"practice",monitor)
    first,second,third=data.laps[:3]
    # Two reports arrive at once. Only lap 3 may be forecast.
    driver.apply((first.model_copy(update={"available_at":second.available_at}),second))
    assert driver.latest==2
    assert driver.pending is None or driver.pending.target==3
    driver.apply((third,))
    assert driver.latest==3 and len(driver.reports)<=3
    stale=first.model_copy(update={"available_at":third.available_at.replace(microsecond=999999)})
    if stale.available_at>third.available_at:
        driver.apply((stale,))
        assert driver.latest==3 and monitor.summary()["outcomes"]["stale_report"]==1


def test_failed_gate_never_estimates():
    data=research_fixture()
    result=replace(qualify(data),gate_passed=False)
    shadow=replay_holdout(data,result)
    assert shadow["scored"]==0 and shadow["monitor"]["outcomes"]["estimated"]==0
    assert shadow["monitor"]["outcomes"]["gate_blocked"]>0
