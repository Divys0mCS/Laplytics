"""Official OpenF1 MQTT TLS transport, optional and never started implicitly."""
import asyncio
from dataclasses import dataclass
from datetime import datetime, timezone
from queue import Empty, Full, Queue
from threading import Event, Lock
from time import monotonic

from app.live.access import SourceMode
from app.live.staging.config import StageConfig

TOPICS=("v1/car_data","v1/location","v1/laps","v1/position")
HOST="mqtt.openf1.org"
PORT=8883
WEBSOCKET_PORT=8084
WEBSOCKET_PATH="/mqtt"
MAX_PACKET_BYTES=256*1024


class TransportInterrupted(ConnectionError):
    """A connection loss or bounded queue overflow; no continuity guarantee."""


class TransportRejected(ValueError):
    """Authentication, protocol or subscription failed; do not retry automatically."""


@dataclass(frozen=True)
class Packet:
    topic: str
    payload: bytes
    received_at: datetime


def make_client():
    import paho.mqtt.client as mqtt
    return mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,reconnect_on_failure=False)


def make_websocket_client():
    import paho.mqtt.client as mqtt
    client=mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,transport="websockets",reconnect_on_failure=False)
    client.ws_set_options(path=WEBSOCKET_PATH)
    return client


class TransportMetrics:
    """Thread-safe, aggregate-only counters across a single transport's attempts."""
    KEYS = ("attempts", "connection_confirmations", "subscription_confirmations",
            "connection_rejections", "subscription_rejections", "connection_failures",
            "connection_timeouts", "idle_timeouts", "unexpected_disconnects",
            "callbacks", "enqueued", "dequeued", "overflow", "retained_ignored",
            "protocol_rejected", "discarded_on_close", "queue_high_water")

    def __init__(self):
        self._lock = Lock()
        self._counts = dict.fromkeys(self.KEYS, 0)

    def increment(self, key, count=1):
        with self._lock:
            self._counts[key] += count

    def queued(self, depth):
        with self._lock:
            self._counts["enqueued"] += 1
            self._counts["queue_high_water"] = max(self._counts["queue_high_water"], depth)

    def summary(self):
        with self._lock:
            return dict(self._counts)


class OpenF1Transport:
    def __init__(self,config: StageConfig, *, client_factory=None, capacity=512, websocket=False,
                 connect_timeout=12.0,idle_timeout=30.0,clock=monotonic):
        if (config.mode!=SourceMode.PROVIDER or not 1<=capacity<=2048
            or not 0<connect_timeout<=60 or not 0<idle_timeout<=120):
            raise ValueError("Invalid provider transport configuration")
        self.config=config
        self.client_factory=client_factory or (make_websocket_client if websocket else make_client)
        self.websocket=websocket
        self.capacity,self.connect_timeout,self.idle_timeout,self.clock=capacity,connect_timeout,idle_timeout,clock
        self.metrics = TransportMetrics()

    async def packets(self):
        self.config.require()
        client=self.client_factory()
        inbox=Queue(maxsize=self.capacity)
        ready,interrupted,rejected,closed=Event(),Event(),Event(),Event()
        expected_mid=None

        def on_connect(c,userdata,flags,reason,properties):
            nonlocal expected_mid
            if reason.is_failure:
                self.metrics.increment("connection_rejections")
                rejected.set()
                return
            self.metrics.increment("connection_confirmations")
            status,expected_mid=c.subscribe([(topic,0) for topic in TOPICS])
            if status!=0:
                self.metrics.increment("subscription_rejections")
                rejected.set()

        def on_subscribe(c,userdata,mid,reasons,properties):
            if mid!=expected_mid or len(reasons)!=len(TOPICS) or any(r.is_failure for r in reasons):
                self.metrics.increment("subscription_rejections")
                rejected.set()
            else:
                self.metrics.increment("subscription_confirmations")
                ready.set()

        def on_message(c,userdata,msg):
            if closed.is_set():
                return
            self.metrics.increment("callbacks")
            if (msg.topic not in TOPICS or len(msg.payload)>MAX_PACKET_BYTES or not ready.is_set()):
                self.metrics.increment("protocol_rejected")
                rejected.set()
                return
            if msg.retain:
                # Retained broker messages are not confirmed current live evidence.
                self.metrics.increment("retained_ignored")
                return
            try:
                inbox.put_nowait(Packet(msg.topic,bytes(msg.payload),datetime.now(timezone.utc)))
                self.metrics.queued(inbox.qsize())
            except Full:
                self.metrics.increment("overflow")
                interrupted.set()

        def on_disconnect(c,userdata,flags,reason,properties):
            if not closed.is_set():
                self.metrics.increment("unexpected_disconnects")
                interrupted.set()

        def on_connect_fail(c, userdata):
            self.metrics.increment("connection_failures")
            interrupted.set()

        client.on_connect=on_connect
        client.on_subscribe=on_subscribe
        client.on_message=on_message
        client.on_disconnect=on_disconnect
        client.on_connect_fail=on_connect_fail
        client.username_pw_set("laplytics-private-stage",password=self.config.token)
        client.tls_set()  # Default TLS client verification; never disable hostname/certificate checks.
        started=False
        try:
            self.metrics.increment("attempts")
            client.connect_async(HOST,WEBSOCKET_PORT if self.websocket else PORT,keepalive=30)
            client.loop_start()
            started=True
            deadline=self.clock()+self.connect_timeout
            while not ready.is_set():
                if rejected.is_set():
                    raise TransportRejected("Provider connection/subscription rejected")
                if interrupted.is_set():
                    raise TransportInterrupted("Provider connection unavailable")
                if self.clock()>=deadline:
                    self.metrics.increment("connection_timeouts")
                    raise TransportInterrupted("Provider connection unavailable")
                await asyncio.sleep(.02)
            last=self.clock()
            while True:
                if rejected.is_set():
                    raise TransportRejected("Provider protocol rejected")
                if interrupted.is_set():
                    raise TransportInterrupted("Provider disconnected or queue overflowed")
                try:
                    packet=inbox.get_nowait()
                except Empty:
                    if self.clock()-last>=self.idle_timeout:
                        self.metrics.increment("idle_timeouts")
                        raise TransportInterrupted("Provider stream idle")
                    await asyncio.sleep(.02)
                    continue
                last=self.clock()
                self.metrics.increment("dequeued")
                yield packet
        finally:
            closed.set()
            if started:
                try:
                    client.disconnect()
                finally:
                    await asyncio.to_thread(client.loop_stop)
                    self.metrics.increment("discarded_on_close", inbox.qsize())
