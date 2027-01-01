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


def test_forecast_accounting_and_recent_mean_baseline():
    from app.prediction.historical.review import review_shadow
    data = research_fixture()
    result = qualify(data)
    shadow = replay_holdout(data, result)
    assert shadow["forecast_accounting_passed"]
    assert shadow["superseded_unscored"] == 0
    assert shadow["batch_supported_examples"] == shadow["scored"]
    assert shadow["scored_fraction_of_batch_supported"] == 1
    assert shadow["recent_mean_mae_ms"] > 0
    checks = review_shadow(shadow)
    assert checks["all_forecasts_accounted_for"] and checks["retains_batch_supported_coverage"]


def test_skipped_target_is_accounted_for_not_scored_from_late_arrival():
    from datetime import timedelta
    data = research_fixture()
    result = qualify(data)
    monitor = Monitor()
    stream = ShadowDriver(result, "practice", monitor)
    first, second, third, fourth = data.laps[:4]
    # First report has supported feature domain in this deterministic fixture.
    stream.apply((first,))
    assert stream.pending is not None and stream.pending.target == 2
    assert stream.apply((fourth,)) is None
    assert stream.superseded == 1
    old = second.model_copy(update={"available_at": fourth.available_at + timedelta(seconds=1)})
    assert stream.apply((old,)) is None
    assert stream.latest == 4 and stream.superseded == 1
