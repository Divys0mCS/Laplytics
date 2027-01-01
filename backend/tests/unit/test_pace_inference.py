import json

import pytest

from app.prediction.inference import ARTIFACT, forecast, packaged_model, validate_artifact
from app.prediction.training import train


def test_packaged_artifact_matches_offline_fit_and_predicts():
    artifact = json.loads(ARTIFACT.read_text())
    fitted = train()
    assert artifact["weights"] == pytest.approx(fitted["weights"])
    assert artifact["intercept"] == pytest.approx(fitted["intercept"])
    assert artifact["calibration_radius_ms"] == pytest.approx(fitted["calibration_radius_ms"])
    for duration in (18000,20000,22000,24000):
        result = forecast([duration],packaged_model())
        assert result["lower_ms"] <= result["prediction_ms"] <= result["upper_ms"]
        assert result["baseline_ms"] == duration
        assert result["validation"] == "synthetic_fixture_only"


@pytest.mark.parametrize("key,value", [("source","real"), ("approved_fixture_only",False),
    ("weights",[float("nan")]*4), ("calibration_radius_ms",-1),("holdout_coverage",.5)])
def test_reject_artifact(key,value):
    artifact = json.loads(ARTIFACT.read_text())
    artifact[key]=value
    with pytest.raises(ValueError):
        validate_artifact(artifact)


def test_outside_training_domain():
    with pytest.raises(ValueError):
        forecast([39000],packaged_model())
