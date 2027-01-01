from app.prediction.historical.model import qualify
from app.prediction.historical.review import event_bootstrap, review_candidate
from test_historical_pace_features import research_fixture


def test_extended_review_uses_paired_rows_and_event_support_gate():
    data = research_fixture()
    result = qualify(data)
    report = review_candidate(data, result)
    assert report["classification"] == "test_fixture" and not report["production_approved"]
    assert not report["extended_batch_gate_passed"]  # Only four calibration/holdout events.
    for label in ("calibration", "holdout"):
        part = report["partitions"][label]
        assert part["scored_examples"] == result.report[label]["eligible"]
        assert part["paired_lap_metrics"]["persistence"]["mae_ms"] == result.report[label]["baseline"]["mae_ms"]
        assert part["paired_lap_metrics"]["candidate"]["mae_ms"] == result.report[label]["candidate"]["mae_ms"]
        assert part["paired_lap_metrics"]["recent_mean"]["mae_ms"] > 0
        assert part["scored_events"] == 4
        assert part["paired_event_comparisons"]["recent_mean"]["event_bootstrap_95pct"] is None
        assert not report["checks"][label + "_event_support"]


def test_event_resampling_repeatable_and_small_samples_abstain():
    assert event_bootstrap([-10, -10, -10, -10]) is None
    result = event_bootstrap([-12, -12, -12, -12, -12])
    assert result["lower_ms"] == result["upper_ms"] == -12
    assert result == event_bootstrap([-12, -12, -12, -12, -12])
