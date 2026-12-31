"""Single-loop multi-client fanout. No network or database I/O in publishing."""
import asyncio
from dataclasses import dataclass, field
from time import monotonic

from app.live.contracts import LiveObservation
from app.live.stream_contract import Cursor, ObservationFrame, ResumeFrame, StatusFrame, StreamFrame, StreamStatus, Topic
from app.live.stream_state import StreamState


class StreamCapacity(ValueError):
    pass


@dataclass(frozen=True)
class Selection:
    drivers: frozenset[int] = frozenset()
    topics: frozenset[Topic] = frozenset()

    def validate(self, state: StreamState):
        if not self.drivers <= state.manifest.driver_numbers:
            raise ValueError("Unknown driver selection")
        if not self.topics <= {"car_data", "location", "timing"}:
            raise ValueError("Unknown topic selection")

    def matches(self, frame: ObservationFrame) -> bool:
        obs = frame.observation
        return ((not self.drivers or obs.driver_number in self.drivers)
                and (not self.topics or obs.channels.kind in self.topics))


@dataclass(eq=False)
class Subscription:
    selection: Selection
    queue: asyncio.Queue[StreamFrame | None]
    closed: bool = field(default=False, init=False)

    async def receive(self) -> StreamFrame | None:
        if self.closed:
            return None
        return await self.queue.get()

    def close(self):
        if self.closed:
            return
        self.closed = True
        while not self.queue.empty():
            self.queue.get_nowait()
        self.queue.put_nowait(None)


class StreamBroker:
    def __init__(self, state: StreamState, *, max_clients: int = 32, queue_size: int = 128):
        if not 1 <= max_clients <= 100 or not 1 <= queue_size <= 1024:
            raise ValueError("Invalid stream capacity")
        self.state = state
        self.max_clients, self.queue_size = max_clients, queue_size
        self._clients: set[Subscription] = set()
        self.overflows = 0
        self.last_publish_at: float | None = None
        self.peak_clients = 0

    @property
    def client_count(self):
        return len(self._clients)

    def subscribe(self, selection: Selection, after: Cursor | None = None) -> tuple[Subscription, list[StreamFrame]]:
        selection.validate(self.state)
        if self.client_count >= self.max_clients:
            raise StreamCapacity("Stream client limit reached")
        # Capture the bootstrap and register atomically: no await between them.
        # Global sequence gaps are valid when a subscription filters records.
        state = self.state
        floor = state.history[0].cursor.sequence - 1 if state.history else state.sequence
        if (after is not None and after.epoch == state.epoch
            and floor <= after.sequence <= state.sequence):
            initial: list[StreamFrame] = [ResumeFrame(**state.scope, cursor=state.cursor,
                after=after.sequence, status=state.status)]
            initial.extend(f for f in state.history
                           if f.cursor.sequence > after.sequence and selection.matches(f))
            # A status frame closes the bootstrap barrier, including an empty replay.
            initial.append(StatusFrame(**state.scope, cursor=state.cursor, status=state.status))
        else:
            snapshot = state.snapshot()
            initial = [snapshot.model_copy(update={
                "observations": [f for f in snapshot.observations if selection.matches(f)]
            })]
        sub = Subscription(selection, asyncio.Queue(maxsize=self.queue_size))
        self._clients.add(sub)
        self.peak_clients = max(self.peak_clients, self.client_count)
        return sub, initial

    def unsubscribe(self, subscription: Subscription):
        self._clients.discard(subscription)
        subscription.close()

    def _offer(self, subscription: Subscription, frame: StreamFrame):
        try:
            subscription.queue.put_nowait(frame)
        except asyncio.QueueFull:
            self.overflows += 1
            self.unsubscribe(subscription)

    def publish(self, observation: LiveObservation):
        frame = self.state.append(observation)
        if frame is None:
            return
        self.last_publish_at = monotonic()
        for subscription in tuple(self._clients):
            if subscription.selection.matches(frame):
                self._offer(subscription, frame)

    def transition(self, status: StreamStatus):
        self.state.transition(status)
        frame = StatusFrame(**self.state.scope, cursor=self.state.cursor, status=status)
        for subscription in tuple(self._clients):
            self._offer(subscription, frame)

    def diagnostics(self):
        return {
            "sequence": self.state.sequence,
            "subscribers": self.client_count, "peak_subscribers": self.peak_clients,
            "client_limit": self.max_clients, "queue_limit": self.queue_size,
            "max_queue_depth": max((s.queue.qsize() for s in self._clients), default=0),
            "history_retained": len(self.state.history), "history_limit": self.state.history.maxlen,
            "duplicates": self.state.duplicates, "conflicts": self.state.conflicts,
            "slow_client_drops": self.overflows,
            "last_publish_age_ms": None if self.last_publish_at is None else
                max(0, round((monotonic() - self.last_publish_at) * 1000)),
        }

    def close(self):
        for subscription in tuple(self._clients):
            self.unsubscribe(subscription)
