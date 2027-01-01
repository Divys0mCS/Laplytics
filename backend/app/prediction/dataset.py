"""A strict completed-lap dataset and chronological session partition."""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from random import Random
from typing import Iterable

SOURCE = "fixture:pace-training-v1"
SEED = 20261231
MIN_MS, MAX_MS = 12000, 40000


@dataclass(frozen=True)
class CompletedLap:
    session: str
    session_start: datetime
    driver: int
    lap: int
    completed_at: datetime
    duration_ms: int
    source: str = SOURCE


def validate(rows: Iterable[CompletedLap]) -> tuple[CompletedLap, ...]:
    rows = tuple(rows)
    if not rows:
        raise ValueError("Empty dataset")
    sessions, previous = {}, {}
    for row in rows:
        if (row.source != SOURCE or not isinstance(row.session, str) or not row.session
            or type(row.driver) is not int or row.driver < 1
            or type(row.lap) is not int or row.lap < 1
            or type(row.duration_ms) is not int or not MIN_MS <= row.duration_ms <= MAX_MS
            or row.session_start.utcoffset() is None or row.completed_at.utcoffset() is None
            or row.completed_at <= row.session_start):
            raise ValueError("Invalid synthetic completed lap")
        if sessions.setdefault(row.session, row.session_start) != row.session_start:
            raise ValueError("Inconsistent session start")
        key = (row.session, row.driver)
        prev = previous.get(key)
        if row.lap != (prev.lap + 1 if prev else 1):
            raise ValueError("Duplicate, missing or out-of-order lap")
        if row.completed_at <= (prev.completed_at if prev else row.session_start):
            raise ValueError("Non-increasing completion time")
        previous[key] = row
    return rows


def fixture_dataset(seed: int = SEED) -> tuple[CompletedLap, ...]:
    """Independent original simulated sessions, no race results or credentials."""
    rng = Random(seed)
    rows = []
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    for session in range(40):
        ts = start + timedelta(days=session)
        offset = rng.uniform(-1100, 1100)
        for driver in range(4):
            pace = 18000 + driver*2000 + offset + rng.uniform(-750, 750)
            drift = rng.uniform(-90, 180)
            elapsed = 0
            for lap in range(1, 9):
                duration = round(pace + drift*(lap-1) + rng.gauss(0, 370))
                elapsed += duration
                rows.append(CompletedLap(f"sim-{session:02}", ts, driver+1, lap,
                                         ts+timedelta(milliseconds=elapsed), duration))
    return validate(rows)


@dataclass(frozen=True)
class Split:
    train: tuple[CompletedLap, ...]
    calibration: tuple[CompletedLap, ...]
    test: tuple[CompletedLap, ...]


def chronological_split(rows: Iterable[CompletedLap]) -> Split:
    rows = validate(rows)
    starts = {r.session: r.session_start for r in rows}
    ordered = sorted(starts, key=starts.get)
    if len(ordered) < 10 or len(set(starts.values())) != len(starts):
        raise ValueError("At least ten distinct session start times required")
    a, b = len(ordered)*6//10, len(ordered)*8//10
    groups = [set(ordered[:a]), set(ordered[a:b]), set(ordered[b:])]
    partitions = [tuple(r for r in rows if r.session in g) for g in groups]
    for earlier, later in zip(partitions, partitions[1:]):
        if max(r.completed_at for r in earlier) >= min(r.session_start for r in later):
            raise ValueError("Overlapping chronological partitions")
    return Split(*partitions)
