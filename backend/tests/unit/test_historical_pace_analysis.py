from app.prediction.historical.analysis import driver_pace, breakdown
from app.prediction.historical.model import qualify
from test_historical_pace_features import research_fixture


def test_observed_pace_and_private_aggregate_breakdown():
    data=research_fixture()
    groups=driver_pace(data)
    assert len(groups)==160
    assert all(r["clean_laps"]==12 and r["median_absolute_deviation_ms"]>=0 for r in groups)
    changed=data.model_copy(update={"laps":tuple(
        r.model_copy(update={"quality":"unknown"}) if r.session_key==10 and r.driver_number==1 else r
        for r in data.laps)})
    first=driver_pace(changed)[0]
    assert first["clean_laps"]==0 and first["median_ms"] is None
    report=breakdown(data,qualify(data))
    assert set(report["by_session_type"])=={"practice","race"}
    assert report["event_mae_ms"]["count"]==4
    assert report["observed_driver_session_groups"]==160
