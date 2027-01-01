"""Replay-only runtime; one producer per process, started on demand."""
import asyncio
import logging
from collections.abc import Sequence

from app.config.settings import settings
from app.live.access import LiveAccessPolicy, SourceMode
from app.live.contracts import LiveObservation
from app.live.ingestion import BatchResult, IngestionStats, ingest
from app.live.normalization import normalize_record
from app.live.replay import FIXTURE_PATH, load_replay
from app.live.stream_broker import StreamBroker
from app.live.signalr_fixture import SignalRFixtureSource
from app.live.stream_state import StreamState

logger = logging.getLogger(__name__)


class BroadcastSink:
    persistent = False

    def __init__(self, broker: StreamBroker):
        self.broker = broker

    async def write_batch(self, events: Sequence[LiveObservation]) -> BatchResult:
        state = self.broker.state
        before = (state.sequence, state.duplicates, state.conflicts)
        for event in events:
            self.broker.publish(event)
        return BatchResult(state.sequence - before[0], state.duplicates - before[1],
                           state.conflicts - before[2])


class FixtureRuntime:
    def __init__(self, *, speed: float = 0.25, history_size: int = 1024,
                 queue_size: int = 128, max_clients: int = 32, source=None):
        self.policy = LiveAccessPolicy()
        self.source = source if source is not None else load_replay(
            FIXTURE_PATH, mode=SourceMode.FIXTURE, policy=self.policy, session_key=1, speed=speed)
        if self.source.mode != SourceMode.FIXTURE or not self.source.manifest.session.source.startswith("fixture:"):
            raise ValueError("FixtureRuntime accepts only synthetic sources")
        if settings.live_ingestion_source == "signalr_fixture":
            if settings.environment not in {"development", "test"}:
                raise ValueError("SignalR fixture adapter is local/test only")
            self.source = SignalRFixtureSource(self.source)
        self.broker = StreamBroker(StreamState(self.source.manifest, self.source.mode,
            self.policy, history_size=history_size), queue_size=queue_size, max_clients=max_clients)
        self.stats = IngestionStats()
        self.task: asyncio.Task | None = None
        self.active_sockets = 0

    def start(self):
        # No await before the task is stored. Concurrent clients share it.
        if self.task is None:
            self.broker.transition("running")
            self.task = asyncio.create_task(self._run(), name="laplytics-fixture-stream")
        return self.task

    async def _run(self):
        try:
            await ingest(self.source, BroadcastSink(self.broker), normalize_record,
                         self.policy, batch_size=1, stats=self.stats)
        except asyncio.CancelledError:
            if self.broker.state.status == "running":
                self.broker.transition("failed")
            raise
        except Exception:
            logger.exception("Synthetic live fixture failed")
            self.broker.transition("failed")
        else:
            self.broker.transition("completed")

    async def close(self):
        if self.task is not None:
            if not self.task.done():
                self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
            if self.broker.state.status == "running":
                self.broker.transition("failed")
        self.broker.close()
