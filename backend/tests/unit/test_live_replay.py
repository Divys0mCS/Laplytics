import asyncio
import pytest
from app.live.access import LiveAccessDenied, LiveAccessPolicy, SourceMode
from app.live.discovery import _date
from app.live.ingestion import ingest
from app.live.memory_sink import MemorySink
from app.live.normalization import normalize_record
from app.live.replay import FIXTURE_PATH, ReplaySource, load_replay


def test_synthetic_end_to_end_and_idempotence():
    async def scenario():
        policy=LiveAccessPolicy(); sink=MemorySink()
        source=load_replay(FIXTURE_PATH,mode=SourceMode.FIXTURE,policy=policy,session_key=1,speed=0)
        first=await ingest(source,sink,normalize_record,policy,batch_size=3)
        second=await ingest(source,sink,normalize_record,policy,batch_size=4)
        assert (first.received,first.inserted,first.duplicates,first.invalid)==(7,6,1,0)
        assert (second.inserted,second.duplicates)==(0,7)
        assert len(sink.records)==6
    asyncio.run(scenario())


def test_replay_order_and_clock():
    async def scenario():
        source=load_replay(FIXTURE_PATH,mode=SourceMode.FIXTURE,policy=LiveAccessPolicy(),session_key=1,speed=0)
        now=[0.0]
        async def sleep(delay): now[0]+=delay
        replay=ReplaySource(source.manifest,list(reversed(source.records)),mode=SourceMode.FIXTURE,speed=2,clock=lambda:now[0],sleep=sleep)
        times=[_date(record.payload["date"]) async for record in replay.events()]
        assert times==sorted(times)
        assert now[0]==.5
    asyncio.run(scenario())


def test_real_replay_requires_approval_and_fixture_path_is_fixed(tmp_path):
    with pytest.raises(LiveAccessDenied):
        load_replay(tmp_path/"external.json",mode=SourceMode.REPLAY,policy=LiveAccessPolicy(),session_key=1)
    with pytest.raises(ValueError,match="bundled"):
        load_replay(tmp_path/"external.json",mode=SourceMode.FIXTURE,policy=LiveAccessPolicy(),session_key=1)
