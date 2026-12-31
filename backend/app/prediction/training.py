"""Fixed Ridge candidate, separated fit/calibration/holdout; offline only."""
from dataclasses import asdict
from math import ceil

import numpy as np
from sklearn.linear_model import Ridge

from app.prediction.dataset import SOURCE, SEED, chronological_split, fixture_dataset
from app.prediction.evaluation import evaluate, persistence
from app.prediction.features import FEATURES, SCHEMA, examples

VERSION = "synthetic-pace-1"
COVERAGE = 0.90


def train() -> dict:
    split = chronological_split(fixture_dataset())
    train_rows, cal, test = (examples(p) for p in (split.train, split.calibration, split.test))
    x = np.array([r.features for r in train_rows])
    # Fixed scaling and regularization; do not tune with the held-out sessions.
    scale = np.array([1000., 1000., 1000., 1.])
    runner = Ridge(alpha=1.0).fit(x/scale, [r.target_ms for r in train_rows])
    weights = runner.coef_/scale
    intercept = float(runner.intercept_)
    def predict(rows):
        return [float(np.dot(r.features, weights)+intercept) for r in rows]
    cal_pred, test_pred = predict(cal), predict(test)
    cal_base, cal_model = evaluate(cal, persistence(cal)), evaluate(cal, cal_pred)
    test_base, test_model = evaluate(test, persistence(test)), evaluate(test, test_pred)
    residuals = sorted(abs(p-r.target_ms) for p,r in zip(cal_pred,cal))
    index = ceil((len(residuals)+1)*COVERAGE)-1
    if index >= len(residuals):
        raise ValueError("Calibration sample too small")
    radius = residuals[index]
    observed = sum(abs(p-r.target_ms)<=radius for p,r in zip(test_pred,test))/len(test)
    approved = (len(cal)>=100 and len(test)>=100
                and cal_model.mae_ms < cal_base.mae_ms
                and test_model.mae_ms < test_base.mae_ms and observed >= 0.80)
    return {
        "version": VERSION, "source": SOURCE, "seed": SEED, "schema": SCHEMA,
        "features": list(FEATURES), "weights": weights.tolist(), "intercept": intercept,
        "domain": [[float(v) for v in pair] for pair in zip(x.min(axis=0),x.max(axis=0))],
        "approved_fixture_only": bool(approved),
        "calibration_radius_ms": float(radius), "nominal_coverage": COVERAGE,
        "holdout_coverage": observed,
        "counts": {"train": len(train_rows), "calibration": len(cal), "test": len(test)},
        "metrics": {"calibration_baseline": asdict(cal_base), "calibration_model": asdict(cal_model),
                    "test_baseline": asdict(test_base), "test_model": asdict(test_model)},
    }
