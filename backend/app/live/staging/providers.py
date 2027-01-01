"""Pluggable private ingestion: all adapters meet the same stage consumer.

No SignalR network connection, discovery, persistence or
public broadcasting is implemented here. The OpenF1 WSS transport is only
constructed for an explicitly authorized StageConfig; tests inject mocks.
"""
import asyncio
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, asdict
from enum import StrEnum
import json
import os
from typing import Protocol

from app.live.access import SourceMode
from app.live.signalr_adapter import SignalREnvelope, decode_message
from app.live.staging.config import StageConfig
from app.live.staging.normalize import NormalizedFrame, normalized_frame
from app.live.staging.transport import OpenF1Transport, Packet, TransportInterrupted, TransportRejected


class IngestionMode(StrEnum):
    REPLAY = "replay"
    OPENF1 = "openf1"
    AUTHORIZED_LIVE = "authorized_live"


def ingestion_mode(env=None):
    env=os.environ if env is None else env
    return IngestionMode(env.get("INGESTION_MODE", "replay"))


class TelemetryProvider(Protocol):
    """Each attempt emits validated typed frames for one exact manifest."""
    config: StageConfig

    def frames(self) -> AsyncIterator[NormalizedFrame]: ...


class PacketProvider:
    """Adapt the existing archive/fixture packet contract to typed frames."""
    def __init__(self, config: StageConfig, source: Callable[[], AsyncIterator[Packet]]):
        self.config, self.source = config, source
        config.require()

    async def frames(self):
        self.config.require()
        stream=self.source()
        try:
            async for packet in stream:
                yield normalized_frame(packet,self.config.manifest)
        finally:
            await stream.aclose()


class OpenF1Provider(PacketProvider):
    """MQTT over TLS WebSocket; bearer token used as MQTT password.

    Transport manages subscription acknowledgement, heartbeat/idle timeout,
    retained message rejection and its bounded callback queue. A caller must
    explicitly supply an approved, active provider config.
    """
    def __init__(self, config, *, client_factory=None, capacity=512, idle_timeout=30, token_manager=None):
        config.require()
        self.transport=OpenF1Transport(config,client_factory=client_factory,
            capacity=capacity,idle_timeout=idle_timeout,websocket=True,token_manager=token_manager)
        super().__init__(config,self.transport.packets)


class AuthorizedSignalRProvider:
    """Offline injected fixture stream only; direct upstream access disabled."""
    def __init__(self, config: StageConfig, source: Callable[[], AsyncIterator[SignalREnvelope]]):
        config.require()
        if config.mode!=SourceMode.FIXTURE:
            raise ValueError("Direct SignalR ingestion is not authorized; use fictional fixtures")
        self.config,self.source=config,source

    async def frames(self):
        self.config.require()
        stream=self.source()
        try:
            async for envelope in stream:
                try:
                    events=decode_message(envelope,self.config.manifest)
                    frames=tuple(normalized_frame(Packet("v1/"+event.topic,
                        json.dumps(event.payload,allow_nan=False,separators=(",",":")).encode(),
                        event.received_at),self.config.manifest) for event in events)
                    # Reject entire compressed message if any inner record fails
                    # canonical validation; never publish partial corrupt groups.
                    if any(frame.value is None for frame in frames):
                        raise ValueError("Invalid decoded observation")
                except (ValueError,KeyError,TypeError,OverflowError,RecursionError,AttributeError):
                    yield NormalizedFrame(self.config.manifest,None)
                    continue
                for frame in frames:
                    yield frame
        finally:
            await stream.aclose()


@dataclass
class BufferMetrics:
    enqueued: int=0
    delivered: int=0
    high_water: int=0
    overflow: int=0
    idle_timeouts: int=0
    discarded: int=0
    attempts: int=0


class BufferedProvider:
    """Bounded FIFO ring behavior; a full buffer is a visible discontinuity.

    No silent overwrite or replay of stale queued frames after interruption.
    Existing run_stage owns backoff, state clearing and retry budgets.
    Heartbeat here is data-delivery inactivity, not an invented provider ping.
    """
    def __init__(self, provider: TelemetryProvider, *, capacity=512, idle_timeout=30.0):
        if not 1<=capacity<=2048 or not 0<idle_timeout<=120:
            raise ValueError("Invalid ingestion buffer settings")
        self.provider,self.config=provider,provider.config
        self.capacity,self.idle_timeout=capacity,idle_timeout
        self.metrics=BufferMetrics()

    def diagnostics(self):
        result=asdict(self.metrics)
        transport=getattr(self.provider,"transport",None)
        if transport is not None:
            result["transport"]=transport.diagnostics()
        return result

    async def frames(self):
        self.config.require()
        self.metrics.attempts+=1
        queue=asyncio.Queue(maxsize=self.capacity)
        source=self.provider.frames()
        pending=None

        async def produce():
            while True:
                try:
                    frame=await asyncio.wait_for(anext(source),self.idle_timeout)
                except StopAsyncIteration:
                    return
                except TimeoutError:
                    self.metrics.idle_timeouts+=1
                    raise TransportInterrupted("Ingestion idle") from None
                except (TransportRejected,TransportInterrupted):
                    raise
                except (ConnectionError,OSError):
                    raise TransportInterrupted("Ingestion interrupted") from None
                if not isinstance(frame,NormalizedFrame) or frame.manifest != self.config.manifest:
                    raise TransportRejected("Provider frame contract mismatch")
                try:
                    queue.put_nowait(frame)
                except asyncio.QueueFull:
                    self.metrics.overflow+=1
                    raise TransportInterrupted("Ingestion buffer overflow") from None
                self.metrics.enqueued+=1
                self.metrics.high_water=max(self.metrics.high_water,queue.qsize())

        task=asyncio.create_task(produce())
        try:
            while True:
                if task.done():
                    task.result()  # fail before delivering any abandoned frames
                    if queue.empty():
                        return
                if not queue.empty():
                    frame=queue.get_nowait()
                else:
                    pending=asyncio.create_task(queue.get())
                    await asyncio.wait({pending,task},return_when=asyncio.FIRST_COMPLETED)
                    if task.done():
                        # If a concurrent read completed after a producer failure,
                        # count that reserved frame as abandoned too.
                        try:
                            task.result()
                        except BaseException:
                            if pending.done() and not pending.cancelled():
                                self.metrics.discarded+=1
                                pending=None
                            raise
                    if not pending.done():
                        pending.cancel()
                        await asyncio.gather(pending,return_exceptions=True)
                        pending=None
                        continue
                    frame=pending.result()
                    pending=None
                self.metrics.delivered+=1
                yield frame
        finally:
            if pending is not None:
                if not pending.done():
                    pending.cancel()
                elif not pending.cancelled():
                    self.metrics.discarded+=1
            if not task.done():
                task.cancel()
            await asyncio.gather(task,*([] if pending is None else [pending]),return_exceptions=True)
            self.metrics.discarded+=queue.qsize()
            await source.aclose()
