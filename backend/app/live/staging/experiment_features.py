"""Additional causal source-time features and bounded role-separated labels."""
from bisect import bisect_left, bisect_right
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from math import fsum, isfinite, sqrt

from app.live.staging.experiment_scope import ROLES, scan_full_sessions
from app.live.staging.research_dataset import HORIZON_SECONDS, MAX_TARGET_DELAY_SECONDS, MAX_EXAMPLES
from app.live.staging.research_features import FEATURE_NAMES, car_series, extract_windows

FEATURE_NAMES_V2 = FEATURE_NAMES + (
    "last_throttle_pct", "last_brake_active", "recent_speed_slope_kph_per_s",
    "speed_std_kph", "acceleration_std_kph_per_s", "gear_change_count",
    "throttle_slope_pct_per_s", "sample_density_hz",
)
MIN_LABELS_PER_CIRCUIT = 20


def std(values):
    mean = fsum(values)/len(values)
    return sqrt(fsum((value-mean)**2 for value in values)/len(values))


def extended_vector(window, points):
    """Use precisely the previously approved trailing window, never future rows."""
    t = tuple(point.at for point in points)
    trailing = points[bisect_left(t,window.start):bisect_right(t,window.anchor)]
    if (len(trailing) != window.samples or trailing[-1].at != window.anchor
            or not all(point.complete for point in trailing)):
        raise ValueError("Incomplete or mismatched trailing feature window")
    span = (trailing[-1].at-trailing[0].at).total_seconds()
    recent = next(p for p in trailing if p.at >= window.anchor-timedelta(seconds=2))
    elapsed = (window.anchor-recent.at).total_seconds()
    if elapsed <= 0 or span <= 0:
        raise ValueError("Insufficient recent causal coverage")
    speed = [p.speed for p in trailing]
    acceleration = [(b.speed-a.speed)/(b.at-a.at).total_seconds() for a,b in zip(trailing,trailing[1:])]
    last = trailing[-1]
    return window.vector + (
        last.throttle, float(last.brake), (last.speed-recent.speed)/elapsed,
        std(speed), std(acceleration), float(sum(a.gear != b.gear for a,b in zip(trailing,trailing[1:]))),
        (last.throttle-trailing[0].throttle)/span, (len(trailing)-1)/span,
    )


@dataclass(frozen=True)
class ExperimentExample:
    role: str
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
        if (self.role not in ROLES or len(self.vector) != len(FEATURE_NAMES_V2)
                or not all(isfinite(x) for x in self.vector) or not isfinite(self.target_speed_kph)
                or not self.feature_start <= self.anchor < self.target_time
                or not HORIZON_SECONDS <= (self.target_time-self.anchor).total_seconds() <= HORIZON_SECONDS+MAX_TARGET_DELAY_SECONDS):
            raise ValueError("Invalid extended causal example")


@dataclass(frozen=True)
class ExperimentDataset:
    examples: tuple[ExperimentExample, ...]
    scope_fingerprint: str
    fictional_self_test: bool

    def partition(self, role):
        if role not in ROLES:
            raise ValueError("Unknown experiment role")
        return tuple(row for row in self.examples if row.role == role)


def label_chunk(scope, config, packets, *, authority):
    authority.require()
    identity = config.manifest.session
    series = car_series(config, packets)
    for driver, points in sorted(series.items()):
        times = tuple(p.at for p in points)
        for window in extract_windows(driver, points):
            idx = bisect_left(times, window.anchor+timedelta(seconds=HORIZON_SECONDS))
            if idx >= len(times):
                continue
            target = points[idx]
            if target.speed is None or target.at-window.anchor > timedelta(seconds=HORIZON_SECONDS+MAX_TARGET_DELAY_SECONDS):
                continue
            # Slice by cached times rather than scanning the whole chunk per anchor.
            trailing = points[bisect_left(times,window.start):bisect_right(times,window.anchor)]
            yield ExperimentExample(scope.role,scope.circuit_key,identity.meeting_key,identity.session_key,driver,
                window.start,window.anchor,target.at,extended_vector(window,trailing),target.speed)


def validate_dataset(dataset):
    keys, circuits, meetings, sessions = set(), {}, {}, {}
    counts = defaultdict(int)
    for row in dataset.examples:
        key = (row.session_key,row.driver,row.anchor)
        if key in keys:
            raise ValueError("Duplicate labeled example")
        keys.add(key)
        if (circuits.setdefault(row.circuit_key,row.role) != row.role
            or meetings.setdefault(row.meeting_key,(row.role,row.circuit_key)) != (row.role,row.circuit_key)
            or sessions.setdefault(row.session_key,(row.role,row.circuit_key,row.meeting_key)) != (row.role,row.circuit_key,row.meeting_key)):
            raise ValueError("Experiment group leakage")
        counts[(row.role,row.circuit_key)] += 1
    if len(keys)>MAX_EXAMPLES or any(count<MIN_LABELS_PER_CIRCUIT for count in counts.values()):
        raise ValueError("Insufficient labeled examples or dataset budget exceeded")
    if any(sum(r==role for r,c in counts)<2 for role in ROLES):
        raise ValueError("Insufficient independent circuits for each role")
    return {role: sum(count for (r,_),count in counts.items() if r==role) for role in ROLES}


def prepare_experiment(scopes, *, authority, confirm_private_authorization, env=None):
    authority.require()
    rows = []
    def consume(scope,config,packets):
        for row in label_chunk(scope,config,packets,authority=authority):
            if len(rows)>=MAX_EXAMPLES:
                raise ValueError("Experiment example budget exceeded")
            rows.append(row)
    report = scan_full_sessions(scopes,authority=authority,confirm_private_authorization=confirm_private_authorization,
                                env=env,on_chunk=consume)
    dataset = ExperimentDataset(tuple(rows),report["fingerprint"],authority.fictional_self_test)
    counts = validate_dataset(dataset)
    labeled_sessions = {row.session_key for row in rows}
    if labeled_sessions != {r["session_key"] for r in report["sessions"]}:
        raise ValueError("Every declared session must contribute usable labels")
    return dataset, report | {"label_counts":counts, "chunk_boundary_windows_dropped":True}
