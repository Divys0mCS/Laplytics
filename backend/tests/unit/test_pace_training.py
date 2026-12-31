from app.prediction.training import train


def test_offline_model_is_reproducible_and_reports_holdout():
    first = train()
    second = train()
    assert first == second
    assert first["counts"] == {"train": 672, "calibration": 224, "test": 224}
    assert first["calibration_radius_ms"] > 0
    assert 0 <= first["holdout_coverage"] <= 1
    assert first["approved_fixture_only"]
    assert first["metrics"]["test_model"]["mae_ms"] < first["metrics"]["test_baseline"]["mae_ms"]
