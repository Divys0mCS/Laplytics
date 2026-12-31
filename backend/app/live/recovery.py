"""Bounded source reconnect policy and machine-readable ingestion monitoring."""
import asyncio
from dataclasses import dataclass, field
from enum import StrEnum
from math import isfinite
from time import monotonic

from app.live.ingestion import IngestionStats, ingest


class SourceDisconnected(ConnectionError):
    """Transport adapter explicitly reports a transient source failure."""


class RunState(StrEnum):
    STARTING = "starting"
    INGESTING = "ingesting"
    RETRYING = "retrying"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass
class RecoveryReport:
    state: RunState = RunState.STARTING
    attempts: int = 0
    retries: int = 0
    elapsed_seconds: float = 0.0
    stats: IngestionStats = field(default_factory=IngestionStats)


async def run_with_recovery(source_factory, sink, normalize, policy, *,
                            max_retries: int = 3, initial_backoff: float = .5,
                            report: RecoveryReport | None = None,
                            sleep=asyncio.sleep, clock=monotonic, **ingest_options) -> RecoveryReport:
    """Retry only explicit transient *source* failures. Repeated events are safe
    with an idempotent sink. Adapter must replay/backfill missed observations;
    reconnect alone cannot guarantee recovery of an unrecorded provider feed.
    """
    if not 0 <= max_retries <= 10 or not isfinite(initial_backoff) or not 0 <= initial_backoff <= 30:
        raise ValueError("Invalid recovery configuration")
    report = report if report is not None else RecoveryReport()
    if report.state != RunState.STARTING or report.attempts or report.retries:
        raise ValueError("Recovery report must be fresh")
    start=clock()
    identity=None
    try:
        while True:
            report.attempts += 1
            report.state=RunState.INGESTING
            try:
                source=source_factory()
                current=(source.mode, source.manifest.session.source, source.manifest.session.session_key)
                if identity is None: identity=current
                elif current != identity: raise ValueError("Retry source identity changed")
                await ingest(source,sink,normalize,policy,stats=report.stats,**ingest_options)
                report.state=RunState.COMPLETED
                return report
            except SourceDisconnected:
                if report.retries >= max_retries:
                    raise
                report.state=RunState.RETRYING
                delay=min(30,initial_backoff*2**report.retries)
                report.retries += 1
                await sleep(delay)
    except asyncio.CancelledError:
        report.state=RunState.CANCELLED
        raise
    except Exception:
        report.state=RunState.FAILED
        raise
    finally:
        report.elapsed_seconds=max(0,clock()-start)
