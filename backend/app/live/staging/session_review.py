"""Fixed-cadence stage coverage for bounded private session reviews."""
import asyncio
from dataclasses import dataclass
from time import monotonic

INTERVAL = 10
MIN_SESSION_SECONDS = 1800
MAX_SESSION_SECONDS = 21600


@dataclass
class Coverage:
    expected: int
    observed: int = 0
    ready: int = 0
    last_slot: int = 0
    consecutive_unready: int = 0
    max_unready: int = 0

    def observe(self, slot, is_ready):
        if type(slot) is not int or not self.last_slot < slot <= self.expected or type(is_ready) is not bool:
            raise ValueError("Invalid observation window")
        missed = slot - self.last_slot - 1
        self.consecutive_unready += missed
        self.max_unready = max(self.max_unready, self.consecutive_unready)
        self.last_slot = slot
        self.observed += 1
        if is_ready:
            self.ready += 1
            self.consecutive_unready = 0
        else:
            self.consecutive_unready += 1
            self.max_unready = max(self.max_unready, self.consecutive_unready)

    def summary(self):
        missed = self.expected - self.observed
        max_unready = max(self.max_unready, self.consecutive_unready + self.expected - self.last_slot)
        fraction = self.ready / self.expected if self.expected else 0.0
        checks = {"all_scheduled_observations_present": missed == 0 and self.expected > 0,
                  "current_coverage_at_least_90pct": fraction >= .9,
                  "no_more_than_three_consecutive_unready": max_unready <= 3}
        return {"expected_windows": self.expected, "observed_windows": self.observed,
                "missing_windows": missed, "ready_windows": self.ready, "ready_fraction": fraction,
                "max_consecutive_unready": max_unready, "checks": checks,
                "passed": all(checks.values())}


async def observe_run(run, get_ready, *, seconds, interval=INTERVAL):
    """Sample only elapsed interior windows; never backfill missed observations."""
    if not 0 < interval < seconds <= MAX_SESSION_SECONDS:
        raise ValueError("Invalid observation cadence")
    coverage = Coverage((seconds-1)//interval)
    start = monotonic()
    task = asyncio.create_task(run)
    slot = 1
    try:
        while slot <= coverage.expected:
            delay = max(0, start + slot * interval - monotonic())
            done, _ = await asyncio.wait({task}, timeout=delay)
            if done:
                break
            actual_slot = max(slot, int((monotonic() - start) // interval))
            if actual_slot > coverage.expected:
                break
            coverage.observe(actual_slot, get_ready() is True)
            slot = actual_slot + 1
        await task
    finally:
        if not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
    return coverage.summary() | {"interval_seconds": interval}
