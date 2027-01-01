import asyncio

from app.live.access import SourceMode
from app.live.staging.config import StageConfig
from app.live.staging.lifecycle import StageReport,run_stage
from app.live.staging.transport import TransportInterrupted,TransportRejected
from test_staging_config import stage_manifest


def test_retry_counts_gap_and_closes_every_stream():
    async def run():
        report=StageReport()
        config=StageConfig(stage_manifest("fixture:local"),SourceMode.FIXTURE)
        closed=[]
        received=[]
        gaps=[]
        async def source():
            try:
                yield report.attempts
                if report.attempts==1:
                    raise TransportInterrupted()
            finally:
                closed.append(True)
        await run_stage(config,source,received.append,lambda:gaps.append(True),report,
                        sleep=lambda _:asyncio.sleep(0))
        assert report.status=="completed" and report.attempts==2 and report.gap_count==1
        assert received==[1,2] and len(closed)==2 and len(gaps)==1
    asyncio.run(run())


def test_auth_failure_never_retries_and_invalid_packets_count():
    async def run():
        report=StageReport()
        config=StageConfig(stage_manifest("fixture:local"),SourceMode.FIXTURE)
        async def source():
            yield 1
            raise TransportRejected("private token")
        def invalid(_):
            raise ValueError("private row")
        await run_stage(config,source,invalid,lambda:None,report)
        assert report.status=="failed" and report.attempts==1 and report.invalid==1
    asyncio.run(run())


def test_factory_failure_retries_and_reports_exhaustion_without_leaking_details():
    async def run():
        report = StageReport()
        config = StageConfig(stage_manifest("fixture:local"), SourceMode.FIXTURE)
        gaps = []
        def fail():
            raise TransportInterrupted("private diagnostic")
        await run_stage(config, fail, lambda _: None, lambda: gaps.append(True), report,
                        max_retries=2, sleep=lambda _: asyncio.sleep(0))
        assert report.status == "failed"
        assert report.stop_reason == "retry_budget_exhausted"
        assert report.last_failure == "transport_interrupted"
        assert (report.attempts, report.retries, report.gap_count) == (3, 2, 3)
        assert len(gaps) == 3 and "private diagnostic" not in str(report.diagnostics())
    asyncio.run(run())


def test_live_elapsed_timeout_and_cleanup():
    async def run():
        report = StageReport()
        config = StageConfig(stage_manifest("fixture:local"), SourceMode.FIXTURE)
        closed = []
        async def source():
            try:
                await asyncio.sleep(10)
                yield 1
            finally:
                closed.append(True)
        task = asyncio.create_task(run_stage(config, source, lambda _: None, lambda: None, report,
                                             max_seconds=.1))
        await asyncio.sleep(.02)
        diagnostic = report.diagnostics()
        assert diagnostic["elapsed_seconds"] > 0 and "_started_at" not in diagnostic
        await task
        assert report.status == "stopped" and report.stop_reason == "runtime_limit"
        assert closed == [True] and report.elapsed_seconds > 0
    asyncio.run(run())


def test_cancelled_source_closes_and_sets_reason():
    async def run():
        report = StageReport()
        config = StageConfig(stage_manifest("fixture:local"), SourceMode.FIXTURE)
        entered = asyncio.Event()
        closed = []
        async def source():
            try:
                entered.set()
                await asyncio.sleep(60)
                yield 1
            finally:
                closed.append(True)
        task = asyncio.create_task(run_stage(config, source, lambda _: None, lambda: None, report))
        await entered.wait()
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        assert closed == [True] and report.stop_reason == "operator_cancelled"
        assert report.status == "stopped"
    asyncio.run(run())
