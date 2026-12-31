"""One private producer, bounded reconnect, honest gap accounting."""
import asyncio
from dataclasses import dataclass
from time import monotonic
from datetime import datetime,timezone

from app.live.access import SourceMode
from app.live.staging.config import StageConfig
from app.live.staging.transport import TransportInterrupted


@dataclass
class StageReport:
    status: str = "idle"
    attempts: int = 0
    retries: int = 0
    gap_count: int = 0
    received: int = 0
    invalid: int = 0
    elapsed_seconds: float = 0.0


def run_budget_seconds(config: StageConfig,requested: float,now: datetime) -> float:
    if config.mode==SourceMode.PROVIDER:
        return min(requested,max(0,(config.manifest.session.ends_at-now).total_seconds()))
    return requested


async def run_stage(config: StageConfig,source_factory,consume,on_gap,report: StageReport,
                    *,max_retries=3,max_seconds=21600,sleep=asyncio.sleep):
    if report.status!="idle" or not 0<=max_retries<=5 or not 0<max_seconds<=21600:
        raise ValueError("Invalid stage run configuration")
    start=monotonic()
    try:
        config.require()
        budget=run_budget_seconds(config,max_seconds,datetime.now(timezone.utc))
        if budget<=0:
            report.status="stopped"
            return
        async with asyncio.timeout(budget):
            while True:
                report.attempts+=1
                report.status="connecting"
                stream=source_factory()
                try:
                    async for packet in stream:
                        report.status="streaming"
                        report.received+=1
                        try:
                            consume(packet)
                        except (ValueError,KeyError,TypeError,OverflowError):
                            report.invalid+=1
                    report.status="completed" if config.mode==SourceMode.FIXTURE else "stopped"
                    return
                except TransportInterrupted:
                    # Reconnect cannot backfill missing packets. Explicitly reset current
                    # displays and increment a discontinuity marker even if retry fails.
                    report.gap_count+=1
                    on_gap()
                    if report.retries>=max_retries:
                        report.status="failed"
                        return
                    report.retries+=1
                    report.status="retrying"
                finally:
                    await stream.aclose()
                await sleep(min(15,2**(report.retries-1)))
                config.require()
    except TimeoutError:
        report.status="stopped"
    except asyncio.CancelledError:
        report.status="stopped"
        raise
    except Exception:
        # Neither provider payload nor exception, token, URL or authorization
        # reference appears in logs/API; the operator sees a generic failure.
        report.status="failed"
    finally:
        report.elapsed_seconds=max(0,monotonic()-start)
