import pytest

from app.live.staging.archive_compare import verify_analytics
from app.live.staging.state import StageState
from test_historical_archive_quality import dataset
from test_historical_archive_fetch import NOW


def test_independent_check_of_measured_metrics(tmp_path):
    config, packets = dataset(tmp_path)
    result = verify_analytics(config, packets, driver=11, reference=22, now=NOW)
    assert result["assessment"] == "passed"
    assert result["checkpoints"] == 12
    assert result["comparisons_available"] == 12
    assert result["total_checks"] > 100
    assert not result["mismatch_counts"]
    assert not result["source_accuracy_verified"]


def test_detect_broken_analytics_and_raw_coordinates(tmp_path):
    config, packets = dataset(tmp_path)
    class Broken(StageState):
        def snapshot(self, *args, **kwargs):
            snap = super().snapshot(*args, **kwargs)
            snap["analytics"]["mean_speed"] = -1
            if snap["drivers"][0]["location"]:
                snap["drivers"][0]["location"]["channels"]["x"] = -999
            return snap
    result = verify_analytics(config, packets, driver=11, reference=22, now=NOW, state_factory=Broken)
    assert result["assessment"] == "limited_or_mismatch"
    assert result["mismatch_counts"]["mean_speed"] == 12
    assert result["mismatch_counts"]["location_x"] == 12


def test_invalid_reference_rejected(tmp_path):
    config, packets = dataset(tmp_path)
    with pytest.raises(ValueError):
        verify_analytics(config, packets, driver=11, reference=11, now=NOW)
