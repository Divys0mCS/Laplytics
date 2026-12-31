import asyncio
from datetime import datetime, timezone
import pytest
from app.live.access import LiveAccessDenied, LiveAccessPolicy, SourceMode
from app.live.contracts import LiveObservation
from app.live.discovery import discover_session
from app.live.ingestion import BatchResult, RawEvent, ingest

NOW = datetime(2026,1,1,tzinfo=timezone.utc)
MANIFEST = discover_session("fixture",[dict(session_key=1,meeting_key=1,session_name="Test",date_start="2026-01-01T00:00:00Z",date_end="2026-01-01T01:00:00Z")],[dict(session_key=1,driver_number=1,full_name="Fixture")],session_key=1)


class Source:
    mode = SourceMode.FIXTURE
    manifest = MANIFEST
    def __init__(self, values): self.values = values
    async def events(self):
        for value in self.values:
            yield RawEvent("car_data", {"speed": value})


class Sink:
    persistent = False
    def __init__(self): self.batches = []
    async def write_batch(self, events):
        self.batches.append(events)
        return BatchResult(inserted=len(events))


def normalize(raw, manifest):
    return LiveObservation(source=manifest.session.source,session_key=1,driver_number=1,
        observed_at=NOW,received_at=NOW,channels={"kind":"car_data","speed_kph":raw.payload["speed"]})


def test_batch_bound_and_validation():
    sink=Sink()
    stats=asyncio.run(ingest(Source([0,5,-1,10,11]),sink,normalize,LiveAccessPolicy(),batch_size=2))
    assert (stats.received,stats.invalid,stats.inserted,stats.batches)==(5,1,4,2)
    assert [len(x) for x in sink.batches]==[2,2]


def test_quiet_stream_flushes_before_next_event():
    async def scenario():
        sink=Sink()
        class Quiet(Source):
            async def events(self):
                yield RawEvent("car_data",{"speed":1})
                await asyncio.sleep(.04)
                assert len(sink.batches)==1
                yield RawEvent("car_data",{"speed":2})
        stats=await ingest(Quiet([]),sink,normalize,LiveAccessPolicy(),flush_interval=.01)
        assert stats.inserted==2
    asyncio.run(scenario())


def test_provider_rejected_before_source_iteration():
    class Provider(Source):
        mode=SourceMode.PROVIDER
        async def events(self):
            raise AssertionError("should not open source")
            yield
    with pytest.raises(LiveAccessDenied):
        asyncio.run(ingest(Provider([]),Sink(),normalize,LiveAccessPolicy()))


def test_failed_sink_not_hidden():
    class Broken(Sink):
        async def write_batch(self, events): raise RuntimeError("storage failed")
    with pytest.raises(RuntimeError,match="storage failed"):
        asyncio.run(ingest(Source([0]),Broken(),normalize,LiveAccessPolicy()))
