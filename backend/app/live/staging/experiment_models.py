"""Fixed development-only model comparison, never evaluate or tune on test data."""
from dataclasses import dataclass
from math import isfinite

import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits

from app.live.staging.research_features import FEATURE_NAMES

CANDIDATES = ("ridge_v1", "ridge_v2", "hist_gradient_v2", "random_forest_v2")
MIN_IMPROVEMENT = .05


def model_for(candidate):
    if candidate in ("ridge_v1", "ridge_v2"):
        return make_pipeline(StandardScaler(),Ridge(alpha=1.0))
    if candidate=="hist_gradient_v2":
        return HistGradientBoostingRegressor(max_iter=60,max_leaf_nodes=15,learning_rate=.1,
                                              min_samples_leaf=20,early_stopping=False,random_state=42)
    if candidate=="random_forest_v2":
        return RandomForestRegressor(n_estimators=48,max_depth=8,min_samples_leaf=5,random_state=42,n_jobs=1)
    raise ValueError("Unregistered candidate")


def matrix(rows,candidate):
    values = np.asarray([row.vector for row in rows],dtype=float)
    return values[:,:len(FEATURE_NAMES)] if candidate=="ridge_v1" else values


def disjoint(left,right,*,left_roles,right_role):
    if not left or not right or any(row.role not in left_roles for row in left) or any(row.role!=right_role for row in right):
        raise ValueError("Unexpected or empty model partition")
    for field in ("circuit_key","meeting_key","session_key"):
        if {getattr(row,field) for row in left}&{getattr(row,field) for row in right}:
            raise ValueError("Model partition leakage")
    if min(len({r.circuit_key for r in rows}) for rows in (left,right)) < 2:
        raise ValueError("Two or more circuits per partition required")


def fit_predict(candidate,training,evaluation):
    with threadpool_limits(limits=1):
        model = model_for(candidate)
        model.fit(matrix(training,candidate),np.asarray([row.target_speed_kph for row in training]))
        predictions = model.predict(matrix(evaluation,candidate))
    return predictions


def metrics(rows,predictions):
    actual = np.asarray([row.target_speed_kph for row in rows],dtype=float)
    baseline = np.asarray([row.vector[0] for row in rows],dtype=float)
    predictions = np.asarray(predictions,dtype=float)
    if predictions.shape != actual.shape or not np.isfinite(predictions).all():
        raise ValueError("Invalid candidate predictions")
    circuits = np.asarray([row.circuit_key for row in rows])
    results = []
    for key in sorted(set(circuits)):
        selected = circuits==key
        errors = predictions[selected]-actual[selected]
        reference = baseline[selected]-actual[selected]
        results.append({"circuit_key":int(key),"examples":int(selected.sum()),
                        "mae_kph":float(np.abs(errors).mean()),"baseline_mae_kph":float(np.abs(reference).mean()),
                        "rmse_kph":float(np.sqrt(np.mean(errors**2))),"baseline_rmse_kph":float(np.sqrt(np.mean(reference**2)))})
    aggregate = {name:sum(r[name] for r in results)/len(results)
                 for name in ("mae_kph","baseline_mae_kph","rmse_kph","baseline_rmse_kph")}
    if not all(isfinite(x) for x in aggregate.values()):
        raise ValueError("Non-finite candidate metrics")
    wins = sum(r["mae_kph"]<r["baseline_mae_kph"] for r in results)
    passed = (aggregate["baseline_mae_kph"]>0
              and aggregate["mae_kph"] <= (1-MIN_IMPROVEMENT)*aggregate["baseline_mae_kph"]
              and wins*2>len(results))
    return {"macro_"+key:value for key,value in aggregate.items()} | {
        "circuits":len(results),"circuit_wins":wins,"examples":len(rows),"majority_and_improvement_gate":passed,
        "per_circuit":results}


@dataclass(frozen=True)
class DevelopmentSelection:
    selected_candidate: str | None
    candidates: tuple[dict, ...]


def select_candidate(training,development,*,authority):
    authority.require()
    training,development = tuple(training),tuple(development)
    disjoint(training,development,left_roles={"train"},right_role="development")
    results = []
    for candidate in CANDIDATES:
        predictions = fit_predict(candidate,training,development)
        results.append({"candidate":candidate,**metrics(development,predictions)})
    eligible = [r for r in results if r["majority_and_improvement_gate"]]
    # Deterministic fixed candidate list; no test labels or parameter sweeps.
    winner = min(eligible,key=lambda r:r["macro_mae_kph"])["candidate"] if eligible else None
    return DevelopmentSelection(winner,tuple(results))
