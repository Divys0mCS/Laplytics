"""Official OpenF1 MQTT TLS transport, optional and never started implicitly."""
import asyncio
from dataclasses import dataclass
from datetime import datetime, timezone
from queue import Empty, Full, Queue
from threading import Event
from time import monotonic

from app.live.access import SourceMode
from app.live.staging.config import StageConfig

TOPICS=("v1/car_data","v1/location","v1/laps","v1/position")
HOST="mqtt.openf1.org"
PORT=8883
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


class OpenF1Transport:
    def __init__(self,config: StageConfig, *, client_factory=make_client, capacity=512,
                 connect_timeout=12.0,idle_timeout=30.0,clock=monotonic):
        if (config.mode!=SourceMode.PROVIDER or not 1<=capacity<=2048
            or not 0<connect_timeout<=60 or not 0<idle_timeout<=120):
            raise ValueError("Invalid provider transport configuration")
        self.config,self.client_factory=config,client_factory
        self.capacity,self.connect_timeout,self.idle_timeout,self.clock=capacity,connect_timeout,idle_timeout,clock

    async def packets(self):
        self.config.require()
        client=self.client_factory()
        inbox=Queue(maxsize=self.capacity)
        ready,interrupted,rejected,closed=Event(),Event(),Event(),Event()
        expected_mid=None

        def on_connect(c,userdata,flags,reason,properties):
            nonlocal expected_mid
            if reason.is_failure:
                rejected.set()
                return
            status,expected_mid=c.subscribe([(topic,0) for topic in TOPICS])
            if status!=0:
                rejected.set()

        def on_subscribe(c,userdata,mid,reasons,properties):
            if mid!=expected_mid or len(reasons)!=len(TOPICS) or any(r.is_failure for r in reasons):
                rejected.set()
            else:
                ready.set()

        def on_message(c,userdata,msg):
            if closed.is_set():
                return
            if (msg.topic not in TOPICS or len(msg.payload)>MAX_PACKET_BYTES or not ready.is_set()):
                rejected.set()
                return
            if msg.retain:
                # Retained broker messages are not confirmed current live evidence.
                return
            try:
                inbox.put_nowait(Packet(msg.topic,bytes(msg.payload),datetime.now(timezone.utc)))
            except Full:
                interrupted.set()

        def on_disconnect(c,userdata,flags,reason,properties):
            if not closed.is_set():
                interrupted.set()

        client.on_connect=on_connect
        client.on_subscribe=on_subscribe
        client.on_message=on_message
        client.on_disconnect=on_disconnect
        client.on_connect_fail=lambda c,userdata:interrupted.set()
        client.username_pw_set("laplytics-private-stage",password=self.config.token)
        client.tls_set()  # Default TLS client verification; never disable hostname/certificate checks.
        started=False
        try:
            client.connect_async(HOST,PORT,keepalive=30)
            client.loop_start()
            started=True
            deadline=self.clock()+self.connect_timeout
            while not ready.is_set():
                if rejected.is_set():
                    raise TransportRejected("Provider connection/subscription rejected")
                if interrupted.is_set() or self.clock()>=deadline:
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
                        raise TransportInterrupted("Provider stream idle")
                    await asyncio.sleep(.02)
                    continue
                last=self.clock()
                yield packet
        finally:
            closed.set()
            if started:
                try:
                    client.disconnect()
                finally:
                    await asyncio.to_thread(client.loop_stop)
