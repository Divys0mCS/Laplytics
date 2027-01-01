"""Volatile aggregate source evidence; no payloads, IDs or secret values exported."""
from collections import deque
from dataclasses import dataclass, field
from math import ceil

from app.live.contracts import LiveObservation
from app.live.staging.normalize import LapReport, PositionReport
from app.live.staging.state import StageState
from app.live.staging.transport import TOPICS, Packet

DISPOSITIONS = ("accepted", "duplicate", "conflict", "stale", "invalid")
FRESH_SECONDS = 10
AGE_SAMPLE_LIMIT = 1024
FIELDS = {
    "v1/car_data": ("speed_kph", "throttle_pct", "brake_active", "gear", "rpm", "drs"),
    "v1/location": ("x", "y", "z"),
    "v1/position": ("position",),
    "v1/laps": ("approximate_start", "duration_ms", "sector_1_ms", "sector_2_ms", "sector_3_ms", "pit_out"),
    "other": (),
}


@dataclass
class TopicEvidence:
    fields: dict[str, int]
    outcomes: dict[str, int] = field(default_factory=lambda: dict.fromkeys(DISPOSITIONS, 0))
    drivers: set[int] = field(default_factory=set)
    fresh_drivers: set[int] = field(default_factory=set)
    fresh: int = 0
    delayed: int = 0
    future: int = 0
    age_samples: deque = field(default_factory=lambda: deque(maxlen=AGE_SAMPLE_LIMIT))

    def summary(self):
        ages = sorted(self.age_samples)
        return {
            "received": sum(self.outcomes.values()),
            "outcomes": dict(self.outcomes),
            "drivers_with_accepted_reports": len(self.drivers),
            "drivers_with_fresh_reports": len(self.fresh_drivers),
            "accepted_field_presence": dict(self.fields),
            "source_age": {
                "fresh": self.fresh,
                "delayed": self.delayed,
                "future": self.future,
                "sample_count_last_1024": len(ages),
                "p95_ms_last_1024": round(ages[ceil(.95 * len(ages)) - 1], 3) if ages else None,
            },
        }


class EvidenceMonitor:
    """Count only what was actually decoded; retain no raw provider records.

    StageState still has its existing bounded in-memory observations. Aggregate
    evidence survives a gap; current stage observations are cleared as usual.
    Lap start is approximate and deliberately excluded from source-age metrics.
    """
    def __init__(self, state: StageState):
        self.state = state
        self.topics = {topic: TopicEvidence(dict.fromkeys(FIELDS[topic], 0))
                       for topic in (*TOPICS, "other")}
        self.gap_resets = 0

    def consume(self, packet: Packet):
        bucket = self.topics.get(packet.topic, self.topics["other"])
        try:
            result = self.state.consume(packet)
        except (ValueError, KeyError, TypeError, OverflowError, RecursionError):
            bucket.outcomes["invalid"] += 1
            raise
        bucket.outcomes[result.disposition] += 1
        if result.disposition != "accepted":
            return result
        observation = result.observation
        if isinstance(observation, LiveObservation):
            number, fields = observation.driver_number, observation.channels
        else:
            assert isinstance(observation, (LapReport, PositionReport))
            number, fields = observation.driver, observation
        bucket.drivers.add(number)
        for name in bucket.fields:
            if getattr(fields, name) is not None:
                bucket.fields[name] += 1
        if not isinstance(observation, LapReport):
            age = (observation.received_at - observation.observed_at).total_seconds()
            bucket.age_samples.append(age * 1000)
            if age < 0:
                bucket.future += 1
            elif age <= FRESH_SECONDS:
                bucket.fresh += 1
                bucket.fresh_drivers.add(number)
            else:
                bucket.delayed += 1
        return result

    def clear_current(self):
        self.gap_resets += 1
        self.state.clear_current()

    def summary(self):
        return {
            "classification": self.state.config.mode.value,
            "expected_driver_count": len(self.state.config.manifest.drivers),
            "topics": {topic: bucket.summary() for topic, bucket in self.topics.items()},
            "drivers_with_fresh_car_and_location": len(
                self.topics["v1/car_data"].fresh_drivers & self.topics["v1/location"].fresh_drivers),
            "gap_resets": self.gap_resets,
            "source_age_definition": "Receipt wall clock minus reported source time; not network latency. Lap start excluded.",
        }
