"""Bounded nonpersistent sink for fixture verification; never silently evicts."""
from collections.abc import Sequence
from app.live.contracts import LiveObservation
from app.live.ingestion import BatchResult


def evidence(event: LiveObservation) -> dict:
    return event.model_dump(mode="json", exclude={"received_at"})


class MemorySink:
    persistent = False

    def __init__(self, capacity: int = 100_000):
        if capacity < 1:
            raise ValueError("Capacity must be positive")
        self.capacity = capacity
        self.records: dict[str, LiveObservation] = {}

    async def write_batch(self, events: Sequence[LiveObservation]) -> BatchResult:
        pending: dict[str, LiveObservation] = {}
        duplicates = conflicts = 0
        for event in events:
            key = event.record_id
            previous = pending.get(key) or self.records.get(key)
            if previous is None:
                if len(self.records)+len(pending) >= self.capacity:
                    raise RuntimeError("Fixture sink capacity reached")
                pending[key] = event
            elif evidence(previous) == evidence(event):
                duplicates += 1
            else:
                conflicts += 1
        self.records.update(pending)
        return BatchResult(len(pending), duplicates, conflicts)
