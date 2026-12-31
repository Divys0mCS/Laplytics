"""Lazy original synthetic traffic with reproducible discontinuities.

No provider network, recordings, credentials or real teams/drivers are used.
Each tick is generated on demand; a reconnect resumes at the next tick after
a deliberately skipped tick, not a replay/backfill of lost evidence.
"""
import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json

from app.live.access import SourceMode
from app.live.discovery import DriverIdentity, SessionIdentity, SessionManifest
from app.live.staging.config import StageConfig
from app.live.staging.transport import Packet, TransportInterrupted

START = datetime(2026, 1, 1, tzinfo=timezone.utc)
SESSION_KEY = 808
LAP_SECONDS = 60


@dataclass(frozen=True)
class SoakSpec:
    seconds: int = 60
    drivers: int = 20
    hz: int = 4
    gaps: tuple[int, ...] = ()
    real_time: bool = False

    def __post_init__(self):
        if (type(self.seconds) is not int or not 1 <= self.seconds <= 14400
            or type(self.drivers) is not int or not 1 <= self.drivers <= 24
            or type(self.hz) is not int or not 1 <= self.hz <= 10
            or type(self.real_time) is not bool or not isinstance(self.gaps, tuple)
            or len(self.gaps) > 3 or any(type(g) is not int or not 1 <= g < self.seconds for g in self.gaps)
            or tuple(sorted(set(self.gaps))) != self.gaps):
            raise ValueError("Invalid synthetic soak configuration")


class SyntheticSoak:
    def __init__(self, spec: SoakSpec):
        self.spec = spec
        self.config = StageConfig(SessionManifest(
            session=SessionIdentity(source="fixture:soak-v1", session_key=SESSION_KEY,
                meeting_key=SESSION_KEY, name="Synthetic reliability session",
                starts_at=START, ends_at=START + timedelta(seconds=spec.seconds)),
            drivers=[DriverIdentity(driver_number=i, name=f"Fixture driver {i:02d}", code=f"D{i:02d}")
                     for i in range(1, spec.drivers + 1)],
        ), SourceMode.FIXTURE)
        self.next_tick = 0
        self.skipped_ticks = 0
        self.emitted = 0
        self.injected_duplicates = 0
        self.injected_conflicts = 0
        self.injected_invalid = 0
        self.injected_stale = 0
        self._running = False

    def _packet(self, topic, row):
        self.emitted += 1
        return Packet("v1/" + topic, json.dumps(row, separators=(",", ":")).encode(),
                      datetime.now(timezone.utc))

    async def packets(self):
        if self._running:
            raise RuntimeError("One synthetic producer at a time")
        self._running = True
        try:
            while self.next_tick < self.spec.seconds * self.spec.hz:
                tick = self.next_tick
                self.next_tick += 1
                elapsed = tick / self.spec.hz
                if self.spec.real_time:
                    await asyncio.sleep(1 / self.spec.hz)
                else:
                    # Yield to other tasks even when the synthetic clock is accelerated.
                    await asyncio.sleep(0)
                if tick % self.spec.hz == 0 and int(elapsed) in self.spec.gaps:
                    self.skipped_ticks += 1
                    raise TransportInterrupted("Synthetic discontinuity")
                date = START + timedelta(seconds=elapsed)
                for driver in self.config.manifest.drivers:
                    number = driver.driver_number
                    base = {"session_key": SESSION_KEY, "meeting_key": SESSION_KEY,
                            "driver_number": number}
                    timed = base | {"date": date.isoformat()}
                    pace = (tick + number * 7) % 100
                    car = timed | {"speed": 120 + pace, "throttle": pace, "brake": 100 if pace < 10 else 0,
                                   "n_gear": 4, "rpm": 6000 + pace * 30, "drs": 0}
                    yield self._packet("car_data", car)
                    yield self._packet("location", timed | {"x": pace, "y": number * 2, "z": 0})
                    if tick % self.spec.hz == 0:
                        yield self._packet("position", timed | {"position": number})
                    if tick and tick % (LAP_SECONDS * self.spec.hz) == 0:
                        yield self._packet("laps", base | {"lap_number": tick // (LAP_SECONDS * self.spec.hz),
                            "date_start": (date - timedelta(seconds=LAP_SECONDS)).isoformat(),
                            "lap_duration": LAP_SECONDS, "duration_sector_1": 20, "duration_sector_2": 20,
                            "duration_sector_3": 20, "is_pit_out_lap": False})
                    # One driver suffices for deterministic duplicate, conflict, stale and
                    # out-of-scope evidence on every 5-second boundary after the first.
                    if number == 1 and tick and tick % (5 * self.spec.hz) == 0:
                        self.injected_duplicates += 1
                        yield self._packet("car_data", car)
                        self.injected_conflicts += 1
                        yield self._packet("car_data", car | {"speed": car["speed"] + 1})
                        self.injected_stale += 1
                        yield self._packet("car_data", car | {"date": (date - timedelta(seconds=1)).isoformat()})
                        self.injected_invalid += 1
                        yield self._packet("car_data", car | {"session_key": SESSION_KEY + 1})
        finally:
            self._running = False
