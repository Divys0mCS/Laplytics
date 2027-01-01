"""One private producer, bounded reconnect, honest gap accounting."""
import asyncio
from dataclasses import asdict, dataclass, field
from time import monotonic
from datetime import datetime, timezone

from app.live.access import SourceMode
from app.live.staging.config import StageConfig
from app.live.staging.archive import HistoricalReplayRejected
from app.live.staging.transport import TransportInterrupted, TransportRejected
from app.live.staging.transport import TransportRotated


@dataclass
class StageReport:
    status: str = "idle"
    attempts: int = 0
    retries: int = 0
    gap_count: int = 0
    credential_rotations: int = 0
    received: int = 0
    invalid: int = 0
    elapsed_seconds: float = 0.0
    stop_reason: str | None = None
    last_failure: str | None = None
    _started_at: float | None = field(default=None, repr=False)

    def diagnostics(self):
        result = asdict(self)
        started = result.pop("_started_at")
        if started is not None:
            result["elapsed_seconds"] = max(0, monotonic() - started)
        return result


def run_budget_seconds(config: StageConfig, requested: float, now: datetime) -> float:
    if config.mode == SourceMode.PROVIDER:
        return min(requested, max(0, (config.manifest.session.ends_at - now).total_seconds()))
    return requested


async def run_stage(config: StageConfig, source_factory, consume, on_gap, report: StageReport,
                    *, max_retries=3, max_seconds=21600, sleep=asyncio.sleep):
    if report.status != "idle" or not 0 <= max_retries <= 5 or not 0 < max_seconds <= 21600:
        raise ValueError("Invalid stage run configuration")
    report._started_at = monotonic()
    try:
        config.require()
        budget = run_budget_seconds(config, max_seconds, datetime.now(timezone.utc))
        if budget <= 0:
            report.status = "stopped"
            report.stop_reason = "session_ended"
            return
        async with asyncio.timeout(budget):
            while True:
                report.attempts += 1
                report.status = "connecting"
                stream = None
                try:
                    stream = source_factory()
                    async for packet in stream:
                        report.status = "streaming"
                        report.received += 1
                        try:
                            consume(packet)
                        except (ValueError, KeyError, TypeError, OverflowError, RecursionError):
                            report.invalid += 1
                    report.status = "completed" if config.mode in {SourceMode.FIXTURE, SourceMode.REPLAY} else "stopped"
                    report.stop_reason = "source_exhausted"
                    return
                except TransportInterrupted as interruption:
                    # A reconnect does not backfill lost packets. Clear current
                    # observations even when the retry budget has been exhausted.
                    report.last_failure = "transport_interrupted"
                    report.gap_count += 1
                    on_gap()
                    if isinstance(interruption,TransportRotated):
                        # MQTT credentials are negotiated on CONNECT. Rotate the
                        # socket before expiry without burning the outage budget.
                        if report.credential_rotations>=24:
                            report.status="failed"
                            report.stop_reason="retry_budget_exhausted"
                            return
                        report.credential_rotations+=1
                        report.last_failure="credential_rotation"
                        report.status="retrying"
                        config.require()
                        continue
                    if report.retries >= max_retries:
                        report.status = "failed"
                        report.stop_reason = "retry_budget_exhausted"
                        return
                    report.retries += 1
                    report.status = "retrying"
                finally:
                    if stream is not None:
                        await stream.aclose()
                await sleep(min(15, 2 ** (report.retries - 1)))
                config.require()
    except HistoricalReplayRejected:
        report.status = "failed"
        report.last_failure = report.stop_reason = "archive_integrity_failed"
    except TransportRejected:
        report.status = "failed"
        report.last_failure = report.stop_reason = "transport_rejected"
    except TimeoutError:
        report.status = "stopped"
        report.stop_reason = "runtime_limit"
    except asyncio.CancelledError:
        report.status = "stopped"
        report.stop_reason = "operator_cancelled"
        raise
    except Exception:
        # Never surface exception details, credentials, payloads or approval references.
        report.status = "failed"
        report.last_failure = report.stop_reason = "unexpected_failure"
    finally:
        report.elapsed_seconds = max(0, monotonic() - report._started_at)
        report._started_at = None
