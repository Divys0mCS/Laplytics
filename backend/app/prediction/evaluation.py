"""Persistence comparator and explicit millisecond error metrics."""
from dataclasses import dataclass
from math import isfinite, sqrt
from statistics import mean
from typing import Sequence

from app.prediction.features import Example


@dataclass(frozen=True)
class Metrics:
    count: int
    mae_ms: float
    rmse_ms: float


def persistence(rows: Sequence[Example]) -> list[float]:
    return [r.features[0] for r in rows]


def evaluate(rows: Sequence[Example], predictions: Sequence[float]) -> Metrics:
    if not rows or len(rows) != len(predictions) or not all(isfinite(v) for v in predictions):
        raise ValueError("Invalid evaluation inputs")
    errors = [p-r.target_ms for r, p in zip(rows, predictions)]
    return Metrics(len(errors), mean(abs(e) for e in errors), sqrt(mean(e*e for e in errors)))
