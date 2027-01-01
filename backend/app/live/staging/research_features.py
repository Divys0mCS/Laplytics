"""Causal source-time feature extraction for explicitly authorized offline research."""
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from math import fsum
import os

from app.live.access import SourceMode
from app.live.contracts import CarChannels, LiveObservation
from app.live.staging.normalize import normalize_packet
from app.live.staging.transport import Packet

FEATURE_NAMES = ("last_speed_kph", "mean_speed_kph", "speed_range_kph",
                 "speed_slope_kph_per_s", "mean_throttle_pct", "brake_sample_fraction",
                 "last_gear", "mean_rpm")
WINDOW_SECONDS = 5
STRIDE_SECONDS = 1
MAX_GAP_SECONDS = 1.5


@dataclass(frozen=True)
class ResearchAuthority:
    """Operator declaration is not independent verification of rights."""
    confirmed_training: bool = False
    approval_reference: str = ""
    fictional_self_test: bool = False

    def require(self):
        if self.fictional_self_test:
            if self.confirmed_training or self.approval_reference:
                raise ValueError("Fictional self-test cannot imply training approval")
        elif self.confirmed_training is not True or not self.approval_reference.strip():
            raise ValueError("Specific model training and evaluation authorization required")


def research_authority(*, confirm_training_authorization, env=None):
    env = os.environ if env is None else env
    authority = ResearchAuthority(confirm_training_authorization, env.get("LAPLYTICS_ML_APPROVAL_REFERENCE", ""))
    authority.require()
    return authority


@dataclass(frozen=True)
class CarPoint:
    at: datetime
    speed: float | None
    throttle: float | None
    brake: bool | None
    gear: int | None
    rpm: int | None

    @property
    def complete(self):
        return all(x is not None for x in (self.speed, self.throttle, self.brake, self.gear, self.rpm))


@dataclass(frozen=True)
class FeatureWindow:
    driver: int
    start: datetime
    anchor: datetime
    samples: int
    vector: tuple[float, ...]


def car_series(config, packets, *, now=None):
    """Decode validated records, deduplicate identical timestamps, reject conflicts."""
    if config.mode != SourceMode.REPLAY or not packets:
        raise ValueError("Authorized historical archive required")
    now = now or datetime.now(timezone.utc)
    config.require(now=now)
    by_driver = defaultdict(dict)
    for packet in packets:
        if packet.topic != "v1/car_data":
            continue
        obs = normalize_packet(Packet(packet.topic, packet.payload, now), config.manifest)
        if not isinstance(obs, LiveObservation) or not isinstance(obs.channels, CarChannels):
            raise ValueError("Unexpected car observation")
        c = obs.channels
        point = CarPoint(obs.observed_at, c.speed_kph, c.throttle_pct, c.brake_active, c.gear, c.rpm)
        previous = by_driver[obs.driver_number].setdefault(point.at, point)
        if previous != point:
            raise ValueError("Conflicting car observations")
    return {d: tuple(sorted(points.values(), key=lambda p:p.at)) for d, points in by_driver.items()}


def extract_windows(driver, points):
    """Only trailing original-source observations; never impute missing or future data."""
    if not points:
        return ()
    rolling = deque()
    windows = []
    last_anchor_bucket = None
    prior = None
    origin = points[0].at
    for point in points:
        if point.at.utcoffset() is None or prior is not None and point.at <= prior.at:
            raise ValueError("Car series must be strictly chronological")
        prior = point
        rolling.append(point)
        while point.at-rolling[0].at > timedelta(seconds=WINDOW_SECONDS):
            rolling.popleft()
        bucket = int((point.at-origin).total_seconds()//STRIDE_SECONDS)
        if bucket == last_anchor_bucket:
            continue
        span = (point.at-rolling[0].at).total_seconds()
        if span < 4 or len(rolling) < 3 or not all(p.complete for p in rolling):
            continue
        if any((b.at-a.at).total_seconds() > MAX_GAP_SECONDS for a,b in zip(rolling,list(rolling)[1:])):
            continue
        last_anchor_bucket = bucket
        speeds = [p.speed for p in rolling]
        vector = (point.speed, fsum(speeds)/len(speeds), max(speeds)-min(speeds),
                  (point.speed-rolling[0].speed)/span, fsum(p.throttle for p in rolling)/len(rolling),
                  sum(p.brake for p in rolling)/len(rolling), float(point.gear),
                  fsum(p.rpm for p in rolling)/len(rolling))
        windows.append(FeatureWindow(driver, rolling[0].at, point.at, len(rolling), vector))
    return tuple(windows)


def archive_features(config, packets, *, authority):
    authority.require()
    series = car_series(config, packets)
    windows = tuple(window for driver, points in sorted(series.items()) for window in extract_windows(driver, points))
    return series, windows
