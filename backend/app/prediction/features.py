"""A prediction at the end of lap n may use only laps 1..n."""
from dataclasses import dataclass
from statistics import mean
from typing import Sequence

from app.prediction.dataset import CompletedLap, MIN_MS, MAX_MS, validate

SCHEMA = "pace-history-v1"
FEATURES = ("last_lap_ms", "recent_mean_ms", "last_minus_mean_ms", "history_count")


def vector(durations: Sequence[int]) -> tuple[float, ...]:
    if not durations or any(type(v) is not int or not MIN_MS <= v <= MAX_MS for v in durations):
        raise ValueError("Invalid completed-lap history")
    recent = durations[-3:]
    avg = mean(recent)
    return float(recent[-1]), float(avg), float(recent[-1]-avg), float(len(recent))


@dataclass(frozen=True)
class Example:
    session: str
    driver: int
    target_lap: int
    features: tuple[float, ...]
    target_ms: int


def examples(rows: Sequence[CompletedLap]) -> tuple[Example, ...]:
    histories: dict[tuple[str, int], list[int]] = {}
    result = []
    for row in validate(rows):
        history = histories.setdefault((row.session, row.driver), [])
        if history:
            result.append(Example(row.session, row.driver, row.lap, vector(history), row.duration_ms))
        history.append(row.duration_ms)
    return tuple(result)
