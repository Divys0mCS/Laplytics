"""In-memory historical next-observed-speed examples with circuit-group isolation."""
from bisect import bisect_left
from dataclasses import dataclass
from datetime import datetime, timedelta
from hashlib import sha256
from math import isfinite

from app.live.staging.archive_quality import inspect_archive
from app.live.staging.corpus import validate_samples, load_sample, archive_digest, MIN_CIRCUITS
from app.live.staging.research_features import archive_features, FEATURE_NAMES

HORIZON_SECONDS = 1
MAX_TARGET_DELAY_SECONDS = .5
MAX_EXAMPLES = 100_000
MIN_EXAMPLES_PER_CIRCUIT = 10


@dataclass(frozen=True)
class ResearchExample:
    circuit_key: int
    meeting_key: int
    session_key: int
    driver: int
    feature_start: datetime
    anchor: datetime
    target_time: datetime
    vector: tuple[float, ...]
    target_speed_kph: float

    def __post_init__(self):
        delay = (self.target_time-self.anchor).total_seconds()
        if (len(self.vector) != len(FEATURE_NAMES) or not all(isfinite(x) for x in self.vector)
            or not isfinite(self.target_speed_kph) or self.feature_start > self.anchor
            or not HORIZON_SECONDS <= delay <= HORIZON_SECONDS+MAX_TARGET_DELAY_SECONDS):
            raise ValueError("Invalid causal example")


@dataclass(frozen=True)
class ResearchDataset:
    examples: tuple[ResearchExample, ...]
    fingerprint: str
    fictional_self_test: bool


def label_windows(config, circuit_key, series, windows):
    """Label from one same-driver archive only, without interpolating future values."""
    session = config.manifest.session
    indexes = {d: tuple(p.at for p in points) for d, points in series.items()}
    result = []
    for window in windows:
        times = indexes[window.driver]
        idx = bisect_left(times, window.anchor+timedelta(seconds=HORIZON_SECONDS))
        if idx >= len(times):
            continue
        point = series[window.driver][idx]
        if point.speed is None or point.at-window.anchor > timedelta(seconds=HORIZON_SECONDS+MAX_TARGET_DELAY_SECONDS):
            continue
        result.append(ResearchExample(circuit_key, session.meeting_key, session.session_key, window.driver,
                                      window.start, window.anchor, point.at, window.vector, point.speed))
    return tuple(result)


def prepare_dataset(samples, *, authority, confirm_private_authorization, env=None):
    # Never load real archive content for ML without separate training/evaluation permission.
    authority.require()
    samples = validate_samples(samples)
    examples, fingerprints, scope_hashes = [], set(), []
    sessions, meetings, circuits = set(), set(), set()
    for sample in samples:
        config, packets = load_sample(sample, confirm_private_authorization=confirm_private_authorization, env=env)
        identity = config.manifest.session
        digest = archive_digest(config, packets)
        if identity.session_key in sessions or identity.meeting_key in meetings or digest in fingerprints:
            raise ValueError("Duplicate meeting, session or archive across corpus")
        if inspect_archive(config, packets)["assessment"] != "coverage_passed":
            raise ValueError("Archive coverage gate not passed")
        sessions.add(identity.session_key)
        meetings.add(identity.meeting_key)
        circuits.add(sample.circuit_key)
        fingerprints.add(digest)
        scope_hashes.append(f"{sample.circuit_key}:{digest}")
        series, windows = archive_features(config, packets, authority=authority)
        rows = label_windows(config, sample.circuit_key, series, windows)
        if not rows or len(examples)+len(rows) > MAX_EXAMPLES:
            raise ValueError("Insufficient usable labels or dataset budget exceeded")
        examples.extend(rows)
        del packets, series, windows, rows
    if len(circuits) < MIN_CIRCUITS:
        raise ValueError("At least three distinct declared circuits required")
    fingerprint = sha256(("phase15-v1|"+"|".join(sorted(scope_hashes))).encode()).hexdigest()
    dataset = ResearchDataset(tuple(examples), fingerprint, authority.fictional_self_test)
    # Exercise the whole split validator before accepting dataset for evaluation.
    circuit_folds(dataset)
    return dataset


def circuit_folds(dataset):
    """Leave one entire circuit out; reject meeting/session aliases across folds."""
    examples = dataset.examples
    groups = {}
    meeting_scope, session_scope = {}, {}
    keys = set()
    for row in examples:
        key = (row.session_key, row.driver, row.anchor)
        if key in keys:
            raise ValueError("Duplicate research example")
        keys.add(key)
        if (meeting_scope.setdefault(row.meeting_key, row.circuit_key) != row.circuit_key or
            session_scope.setdefault(row.session_key, (row.meeting_key,row.circuit_key)) != (row.meeting_key,row.circuit_key)):
            raise ValueError("Meeting or session assigned to multiple circuit groups")
        groups.setdefault(row.circuit_key, []).append(row)
    if len(groups) < MIN_CIRCUITS or any(len(rows) < MIN_EXAMPLES_PER_CIRCUIT for rows in groups.values()):
        raise ValueError("Insufficient held-out circuit support")
    folds = []
    for held_out in sorted(groups):
        train = tuple(row for circuit, rows in groups.items() if circuit != held_out for row in rows)
        test = tuple(groups[held_out])
        if (set(row.meeting_key for row in train) & set(row.meeting_key for row in test) or
            set(row.session_key for row in train) & set(row.session_key for row in test)):
            raise ValueError("Group leakage")
        folds.append((held_out, train, test))
    return tuple(folds)
