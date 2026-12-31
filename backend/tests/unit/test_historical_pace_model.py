from app.prediction.historical.model import qualify, predictions
from app.prediction.historical.features import examples, split_events
from test_historical_pace_features import research_fixture


def test_repeatable_private_fit_only_reports_conditional_metrics():
    data=research_fixture()
    result=qualify(data)
    assert result.report==qualify(data).report
    assert result.classification=="test_fixture"
    assert result.report["production_approved"] is False
    assert result.report["partition_event_counts"]==[12,4,4]
    holdout=result.report["holdout"]
    assert 0<holdout["eligible"]<=holdout["examples"]
    assert holdout["baseline"]["count"]==holdout["candidate"]["count"]
    assert result.report["interval"]["radius_ms"]>0
    assert result.candidate.estimate((1e8,1e8,0.,1.),"race") is None
    assert result.candidate.estimate((85000.,85000.,0.,1.),"qualifying") is None


def test_holdout_only_change_does_not_change_fit_or_calibration():
    data=research_fixture()
    split=split_events(data)
    changed=data.model_copy(update={"laps":tuple(
        r.model_copy(update={"duration_ms":r.duration_ms+100}) if r.session_key//10 in split.holdout else r
        for r in data.laps)})
    a,b=qualify(data),qualify(changed)
    assert a.candidate==b.candidate and a.radius_ms==b.radius_ms
    assert a.report["calibration"]==b.report["calibration"]
