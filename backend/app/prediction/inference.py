"""Pure numeric inference from a packaged, reviewed synthetic JSON model."""
from dataclasses import dataclass
from functools import lru_cache
from math import ceil, floor, isfinite
from pathlib import Path
import json
from typing import Sequence

from app.prediction.dataset import SOURCE, SEED, MIN_MS, MAX_MS
from app.prediction.features import SCHEMA, FEATURES, vector

VERSION = "synthetic-pace-1"
ARTIFACT = Path(__file__).parent / "artifacts" / (VERSION + ".json")


@dataclass(frozen=True)
class PaceModel:
    weights: tuple[float, ...]
    intercept: float
    domain: tuple[tuple[float, float], ...]
    radius: float


def number(value):
    return type(value) in (int, float) and isfinite(value)


def validate_artifact(data: dict) -> PaceModel:
    if not isinstance(data, dict):
        raise ValueError("Invalid model artifact")
    if (data.get("version"), data.get("source"), data.get("seed"), data.get("schema"),
        data.get("features"), data.get("approved_fixture_only"), data.get("nominal_coverage")) != (
            VERSION, SOURCE, SEED, SCHEMA, list(FEATURES), True, 0.9):
        raise ValueError("Unapproved model provenance")
    try:
        weights, intercept, domain, radius = (data[k] for k in
            ("weights", "intercept", "domain", "calibration_radius_ms"))
        counts, metrics, coverage = data["counts"], data["metrics"], data["holdout_coverage"]
        if (not isinstance(weights, list) or len(weights)!=len(FEATURES)
            or not all(number(w) and abs(w)<10000 for w in weights)
            or not number(intercept) or abs(intercept)>MAX_MS
            or not isinstance(domain, list) or len(domain)!=len(FEATURES)
            or not all(isinstance(pair,list) and len(pair)==2 and all(number(j) for j in pair)
                       and pair[0]<=pair[1] for pair in domain)
            or not number(radius) or not 0<radius<MAX_MS
            or not number(coverage) or not .8<=coverage<=1
            or any(type(counts[k]) is not int or counts[k]<100 for k in ("train","calibration","test"))):
            raise ValueError("Invalid model values")
        for split in ("calibration", "test"):
            baseline, candidate = (metrics[split+"_"+kind] for kind in ("baseline","model"))
            for record in (baseline,candidate):
                if record["count"]!=counts[split] or not all(number(record[k]) and record[k]>=0
                                                             for k in ("mae_ms","rmse_ms")):
                    raise ValueError("Invalid model evaluation")
            if candidate["mae_ms"]>=baseline["mae_ms"]:
                raise ValueError("Model did not pass baseline gate")
    except (KeyError, TypeError, OverflowError) as exc:
        raise ValueError("Malformed model artifact") from exc
    return PaceModel(tuple(weights), intercept, tuple(tuple(pair) for pair in domain), radius)


@lru_cache(maxsize=1)
def packaged_model() -> PaceModel:
    # No user-selected paths, uploads, pickle, code execution or online retraining.
    return validate_artifact(json.loads(ARTIFACT.read_text(encoding="utf-8")))


def forecast(history: Sequence[int], model: PaceModel) -> dict:
    features = vector(history)
    if any(not low<=v<=high for v,(low,high) in zip(features,model.domain)):
        raise ValueError("Completed-lap history outside synthetic training domain")
    estimate = sum(w*v for w,v in zip(model.weights,features))+model.intercept
    if not MIN_MS<=estimate-model.radius<=estimate+model.radius<=MAX_MS:
        raise ValueError("Prediction outside synthetic duration domain")
    return {"model_version": VERSION, "prediction_ms": round(estimate),
            "baseline_ms": history[-1], "lower_ms": floor(estimate-model.radius),
            "upper_ms": ceil(estimate+model.radius), "nominal_coverage": 0.9,
            "history_count": min(len(history),3), "validation": "synthetic_fixture_only"}
