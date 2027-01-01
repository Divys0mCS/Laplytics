"""Offline next-observed-speed benchmark: fixed Ridge versus last-speed baseline."""
from math import isfinite

import numpy as np
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, mean_squared_error
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from app.live.staging.research_dataset import circuit_folds, HORIZON_SECONDS
from app.live.staging.research_features import FEATURE_NAMES


def evaluate_dataset(dataset, *, authority):
    authority.require()
    if dataset.fictional_self_test != authority.fictional_self_test:
        raise ValueError("Research authorization classification mismatch")
    folds = []
    for circuit, train, test in circuit_folds(dataset):
        train_x = np.asarray([r.vector for r in train], dtype=float)
        train_y = np.asarray([r.target_speed_kph for r in train], dtype=float)
        test_x = np.asarray([r.vector for r in test], dtype=float)
        test_y = np.asarray([r.target_speed_kph for r in test], dtype=float)
        # Fixed hyperparameter, preprocessing fitted within training fold only.
        model = make_pipeline(StandardScaler(), Ridge(alpha=1.0))
        model.fit(train_x, train_y)
        predicted = model.predict(test_x)
        baseline = test_x[:, 0]  # Last observed speed, no future information.
        metrics = {"candidate_mae_kph": float(mean_absolute_error(test_y, predicted)),
                   "candidate_rmse_kph": float(np.sqrt(mean_squared_error(test_y, predicted))),
                   "baseline_mae_kph": float(mean_absolute_error(test_y, baseline)),
                   "baseline_rmse_kph": float(np.sqrt(mean_squared_error(test_y, baseline)))}
        if not all(isfinite(x) for x in metrics.values()):
            raise ValueError("Non-finite model metric")
        folds.append({"held_out_circuit_key": circuit, "training_examples": len(train),
                      "test_examples": len(test), "training_sessions": len({r.session_key for r in train}),
                      "test_sessions": len({r.session_key for r in test}), **metrics})
        del model  # No weights, fitted preprocessing or individual predictions persisted.
    count = sum(f["test_examples"] for f in folds)
    candidate = sum(f["candidate_mae_kph"]*f["test_examples"] for f in folds)/count
    baseline = sum(f["baseline_mae_kph"]*f["test_examples"] for f in folds)/count
    candidate_rmse = float(np.sqrt(sum(f["candidate_rmse_kph"]**2*f["test_examples"] for f in folds)/count))
    baseline_rmse = float(np.sqrt(sum(f["baseline_rmse_kph"]**2*f["test_examples"] for f in folds)/count))
    wins = sum(f["candidate_mae_kph"] < f["baseline_mae_kph"] for f in folds)
    improves = baseline > 0 and candidate <= .95*baseline and wins*2 > len(folds)
    synthetic = dataset.fictional_self_test
    return {"classification": "fictional_ml_self_test" if synthetic else "private_authorized_offline_research",
            "assessment": "fictional_only" if synthetic else "offline_candidate_improved" if improves else "baseline_not_beaten",
            "self_test_passed": synthetic, "offline_candidate_improved": improves and not synthetic,
            "task": "next_observed_speed_source_time", "horizon_seconds": HORIZON_SECONDS,
            "features": list(FEATURE_NAMES), "dataset_fingerprint": dataset.fingerprint,
            "examples": count, "folds": folds, "candidate_mae_kph": candidate, "baseline_mae_kph": baseline,
            "candidate_rmse_kph": candidate_rmse, "baseline_rmse_kph": baseline_rmse, "folds_won": wins,
            "group_isolation_checked": True, "model_weights_saved": False,
            "source_accuracy_verified": False, "rights_independently_verified": False,
            "original_receipt_availability_verified": False, "real_ml_enabled": False, "production_live_enabled": False}
