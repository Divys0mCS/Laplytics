"""Timestamp-ordered replay for the same ingestion interface as a live source."""
import asyncio
from collections.abc import Sequence
import json
from math import isfinite
from pathlib import Path
from time import monotonic

from app.live.access import LiveAccessPolicy, SourceMode
from app.live.discovery import SessionManifest, discover_session, _date
from app.live.ingestion import RawEvent

FIXTURE_PATH = Path(__file__).resolve().parents[2] / "data/live/synthetic_session.json"
MAX_FILE_BYTES = 64 * 1024 * 1024
MAX_EVENTS = 250_000


class ReplaySource:
    def __init__(self, manifest: SessionManifest, records: Sequence[RawEvent], *,
                 mode: SourceMode, speed: float = 1.0, clock=monotonic, sleep=asyncio.sleep):
        if mode not in (SourceMode.FIXTURE, SourceMode.REPLAY):
            raise ValueError("Replay requires fixture or replay mode")
        if not isfinite(speed) or not 0 <= speed <= 1000:
            raise ValueError("Replay speed must be between 0 and 1000")
        if len(records) > MAX_EVENTS:
            raise ValueError("Replay event limit exceeded")
        self.manifest, self.mode, self.speed = manifest, mode, speed
        self.clock, self.sleep = clock, sleep
        self.records = sorted(records, key=lambda r: _date(r.payload["date"]))

    async def events(self):
        if not self.records:
            return
        start = self.clock()
        first = _date(self.records[0].payload["date"])
        for record in self.records:
            if self.speed:
                offset = (_date(record.payload["date"])-first).total_seconds()/self.speed
                delay = offset-(self.clock()-start)
                if delay > 0:
                    await self.sleep(delay)
            yield record


def load_replay(path: Path, *, mode: SourceMode, policy: LiveAccessPolicy,
                session_key: int, speed: float = 1.0) -> ReplaySource:
    policy.require(mode)
    if mode == SourceMode.FIXTURE and path.resolve() != FIXTURE_PATH.resolve():
        raise ValueError("Fixture mode is restricted to the bundled synthetic fixture")
    if mode not in (SourceMode.FIXTURE, SourceMode.REPLAY):
        raise ValueError("Invalid replay mode")
    with path.open("rb") as file:
        content = file.read(MAX_FILE_BYTES+1)
    if len(content) > MAX_FILE_BYTES:
        raise ValueError("Replay file limit exceeded")
    doc=json.loads(content)
    if mode == SourceMode.REPLAY and doc["source"].startswith("fixture:"):
        raise ValueError("Real replay may not use the synthetic fixture namespace")
    manifest=discover_session(doc["source"],doc["sessions"],doc["drivers"],session_key=session_key)
    records=doc["events"]
    if not isinstance(records,list) or len(records)>MAX_EVENTS:
        raise ValueError("Invalid replay record count")
    return ReplaySource(manifest,[RawEvent(x["topic"],x["payload"]) for x in records],mode=mode,speed=speed)
