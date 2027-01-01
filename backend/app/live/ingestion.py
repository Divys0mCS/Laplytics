"""Asynchronous ingestion independent of provider transport and storage."""
import asyncio
from collections.abc import AsyncIterator, Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from app.live.access import LiveAccessPolicy, SourceMode
from app.live.contracts import LiveObservation
from app.live.discovery import SessionManifest


@dataclass(frozen=True)
class RawEvent:
    topic: str
    payload: dict
    received_at: datetime | None = None


@dataclass(frozen=True)
class BatchResult:
    inserted: int = 0
    duplicates: int = 0
    conflicts: int = 0


class LiveSource(Protocol):
    mode: SourceMode
    manifest: SessionManifest

    def events(self) -> AsyncIterator[RawEvent]: ...


class ObservationSink(Protocol):
    persistent: bool

    async def write_batch(self, events: Sequence[LiveObservation]) -> BatchResult: ...


@dataclass
class IngestionStats:
    received: int = 0
    invalid: int = 0
    inserted: int = 0
    duplicates: int = 0
    conflicts: int = 0
    batches: int = 0


Normalizer = Callable[[RawEvent, SessionManifest], LiveObservation]


async def ingest(source: LiveSource, sink: ObservationSink, normalize: Normalizer,
                 policy: LiveAccessPolicy, *, batch_size: int = 100,
                 flush_interval: float = 1.0, stats: IngestionStats | None = None) -> IngestionStats:
    """Bound batches, flush quiet streams on a timer and propagate sink errors.

    The source has at most one pending read; there is no unbounded queue. A
    caller may retain stats across retries. Sink commits must be idempotent.
    """
    if not 1 <= batch_size <= 1000 or not 0 < flush_interval <= 60:
        raise ValueError("Invalid batch configuration")
    policy.require(source.mode, persist=sink.persistent)
    stats = stats if stats is not None else IngestionStats()
    batch: list[LiveObservation] = []
    stream = aiter(source.events())
    pending = None
    deadline = None
    loop = asyncio.get_running_loop()

    async def flush():
        nonlocal deadline
        if not batch:
            return
        result = await sink.write_batch(tuple(batch))
        if min(result.inserted, result.duplicates, result.conflicts) < 0 or (result.inserted + result.duplicates + result.conflicts != len(batch)):
            raise RuntimeError("Invalid sink accounting")
        stats.inserted += result.inserted
        stats.duplicates += result.duplicates
        stats.conflicts += result.conflicts
        stats.batches += 1
        batch.clear()
        deadline = None

    try:
        while True:
            if pending is None:
                pending = asyncio.ensure_future(anext(stream))
            timeout = None if deadline is None else max(0, deadline-loop.time())
            done, _ = await asyncio.wait({pending}, timeout=timeout)
            if not done:
                await flush()
                continue
            try:
                raw = pending.result()
            except StopAsyncIteration:
                await flush()
                return stats
            except Exception:
                # Preserve already validated records before reporting a source failure.
                await flush()
                raise
            finally:
                pending = None
            stats.received += 1
            try:
                event = normalize(raw, source.manifest)
                if (event.session_key != source.manifest.session.session_key
                    or event.source != source.manifest.session.source
                    or event.driver_number not in source.manifest.driver_numbers):
                    raise ValueError("Observation outside manifest")
            except (ValueError, KeyError, TypeError):
                stats.invalid += 1
                if deadline is not None and loop.time() >= deadline:
                    await flush()
                continue
            if not batch:
                deadline = loop.time() + flush_interval
            batch.append(event)
            if len(batch) >= batch_size or loop.time() >= deadline:
                await flush()
    finally:
        if pending is not None and not pending.done():
            pending.cancel()
            await asyncio.gather(pending, return_exceptions=True)
        close = getattr(stream, "aclose", None)
        if close:
            await close()
