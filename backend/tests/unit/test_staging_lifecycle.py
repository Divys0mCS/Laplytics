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
