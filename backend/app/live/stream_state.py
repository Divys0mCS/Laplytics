"""Bounded, single-event-loop session state and arrival-ordered log."""
from collections import deque
from uuid import uuid4

from app.live.access import LiveAccessPolicy, SourceMode
from app.live.contracts import LiveObservation
from app.live.discovery import SessionManifest
from app.live.stream_contract import Cursor, ObservationFrame, SnapshotFrame, StreamStatus


class StreamState:
    def __init__(self, manifest: SessionManifest, mode: SourceMode,
                 policy: LiveAccessPolicy, *, history_size: int = 1024):
        policy.require(mode, public=True)
        if not 1 <= history_size <= 10000:
            raise ValueError("Invalid stream history size")
        self.manifest = manifest.model_copy(deep=True)
        self.mode = mode
        self.epoch = uuid4()
        self.sequence = 0
        self.status: StreamStatus = "idle"
        self.history: deque[ObservationFrame] = deque(maxlen=history_size)
        self._seen: set[str] = set()
        self._latest: dict[tuple[int, str], ObservationFrame] = {}
        self.duplicates = 0
        self.conflicts = 0

    @property
    def scope(self):
        return dict(source=self.manifest.session.source,
                    session_key=self.manifest.session.session_key, mode=self.mode)

    @property
    def cursor(self):
        return Cursor(epoch=self.epoch, sequence=self.sequence)

    def transition(self, status: StreamStatus):
        if status not in {"idle": ("running",), "running": ("completed", "failed"),
                          "completed": (), "failed": ()}[self.status]:
            raise ValueError("Invalid stream lifecycle transition")
        self.status = status

    def append(self, observation: LiveObservation) -> ObservationFrame | None:
        if self.status != "running":
            raise ValueError("Stream is not running")
        if (observation.source != self.scope["source"]
            or observation.session_key != self.scope["session_key"]
            or observation.driver_number not in self.manifest.driver_numbers):
            raise ValueError("Observation outside stream scope")
        key = (observation.driver_number, observation.channels.kind)
        current = self._latest.get(key)
        record_id = observation.record_id
        if record_id in self._seen or (current and current.observation.record_id == record_id):
            previous = current if current and current.observation.record_id == record_id else next(
                item for item in self.history if item.observation.record_id == record_id)
            if previous.observation.channels == observation.channels:
                self.duplicates += 1
            else:
                self.conflicts += 1
            return None
        frame = ObservationFrame(**self.scope,
            cursor=Cursor(epoch=self.epoch, sequence=self.sequence + 1),
            observation=observation.model_copy(deep=True))
        if len(self.history) == self.history.maxlen:
            self._seen.remove(self.history[0].observation.record_id)
        self.history.append(frame)
        self._seen.add(record_id)
        self.sequence = frame.cursor.sequence
        # Arrival order is used for recovery, source time for current state.
        if current is None or observation.observed_at > current.observation.observed_at:
            self._latest[key] = frame
        return frame

    def snapshot(self) -> SnapshotFrame:
        return SnapshotFrame(**self.scope, cursor=self.cursor, manifest=self.manifest,
                             status=self.status, observations=sorted(
                                 self._latest.values(), key=lambda item: item.cursor.sequence))
