import asyncio
import pytest
from app.live.access import LiveAccessPolicy, SourceMode
from app.live.ingestion import RawEvent
from app.live.memory_sink import MemorySink
from app.live.normalization import normalize_record
from app.live.recovery import RecoveryReport, RunState, SourceDisconnected, run_with_recovery
from app.live.replay import FIXTURE_PATH, load_replay


def test_source_interruption_retries_and_recovers_without_duplicate_storage():
    async def scenario():
        policy=LiveAccessPolicy(); sink=MemorySink(); report=RecoveryReport(); delays=[]
        original=load_replay(FIXTURE_PATH,mode=SourceMode.FIXTURE,policy=policy,session_key=1,speed=0)
        class Interrupted:
            mode=original.mode
            manifest=original.manifest
            async def events(self):
                yield original.records[0]
                raise SourceDisconnected("simulated drop")
        def factory(): return Interrupted() if report.attempts==1 else original
        async def sleep(delay): delays.append(delay)
        result=await run_with_recovery(factory,sink,normalize_record,policy,report=report,sleep=sleep)
        assert result.state==RunState.COMPLETED
        assert (result.attempts,result.retries,result.stats.inserted,result.stats.duplicates)==(2,1,6,2)
        assert delays==[.5]
    asyncio.run(scenario())


def test_bounded_retries_and_unrelated_failure():
    async def scenario():
        report=RecoveryReport()
        def factory(): raise SourceDisconnected("offline")
        async def sleep(delay): pass
        with pytest.raises(SourceDisconnected):
            await run_with_recovery(factory,MemorySink(),normalize_record,LiveAccessPolicy(),report=report,max_retries=2,sleep=sleep)
        assert report.state==RunState.FAILED and report.attempts==3
        bad=RecoveryReport()
        def broken(): raise ValueError("invalid settings")
        with pytest.raises(ValueError):
            await run_with_recovery(broken,MemorySink(),normalize_record,LiveAccessPolicy(),report=bad)
        assert bad.state==RunState.FAILED and bad.attempts==1
    asyncio.run(scenario())
