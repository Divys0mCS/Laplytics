import asyncio
from datetime import datetime,timezone
from types import SimpleNamespace

import pytest

from app.live.access import LiveAccessPolicy,SourceMode
from app.live.staging.config import StageConfig
from app.live.staging.transport import OpenF1Transport,TOPICS,HOST,PORT,TransportRejected,TransportInterrupted
from test_staging_config import stage_manifest


class FakeClient:
    def __init__(self, *, rejected=False, burst=1):
        self.failure=rejected
        self.burst=burst
        self.stopped=False
        self.tls=False
    def username_pw_set(self,*a,**k):
        self.credentials=k
    def tls_set(self):
        self.tls=True
    def connect_async(self,host,port,keepalive):
        assert (host,port)==(HOST,PORT)
    def subscribe(self,topics):
        assert topics==[(t,0) for t in TOPICS]
        return 0,1
    def loop_start(self):
        reason=SimpleNamespace(is_failure=self.failure)
        self.on_connect(self,None,None,reason,None)
        if not self.failure:
            self.on_subscribe(self,None,1,[reason]*len(TOPICS),None)
            for _ in range(self.burst):
                self.on_message(self,None,SimpleNamespace(topic=TOPICS[0],payload=b'{}',retain=False))
    def disconnect(self):
        pass
    def loop_stop(self):
        self.stopped=True


def config(monkeypatch):
    manifest=stage_manifest()
    # The only wall-clock check is replaced by a deliberately fictional active test window.
    monkeypatch.setattr(StageConfig,"require",lambda self:None)
    return StageConfig(manifest,SourceMode.PROVIDER,LiveAccessPolicy(True,"fixture test"),"test-token")


def test_mqtt_subscribe_tls_and_close(monkeypatch):
    async def run():
        client=FakeClient()
        transport=OpenF1Transport(config(monkeypatch),client_factory=lambda:client)
        stream=transport.packets()
        packet=await anext(stream)
        assert packet.topic==TOPICS[0] and packet.payload==b'{}'
        await stream.aclose()
        assert client.tls and client.stopped
    asyncio.run(run())


@pytest.mark.parametrize("rejected,burst,expected",[(True,1,TransportRejected),(False,3,TransportInterrupted)])
def test_mqtt_rejection_and_overflow_fail_closed(monkeypatch,rejected,burst,expected):
    async def run():
        client=FakeClient(rejected=rejected,burst=burst)
        stream=OpenF1Transport(config(monkeypatch),client_factory=lambda:client,capacity=1).packets()
        with pytest.raises(expected):
            await anext(stream)
        assert client.stopped
    asyncio.run(run())


def test_transport_metrics_report_confirmation_and_queue_accounting(monkeypatch):
    async def run():
        client = FakeClient(burst=2)
        transport = OpenF1Transport(config(monkeypatch), client_factory=lambda: client)
        stream = transport.packets()
        await anext(stream)
        await stream.aclose()
        metrics = transport.metrics.summary()
        assert metrics["attempts"] == metrics["connection_confirmations"] == metrics["subscription_confirmations"] == 1
        assert metrics["callbacks"] == metrics["enqueued"] == 2
        assert metrics["dequeued"] == metrics["discarded_on_close"] == 1
        assert metrics["queue_high_water"] == 2
        assert "token" not in str(metrics)
    asyncio.run(run())


def test_retained_packets_cannot_be_live_evidence(monkeypatch):
    class RetainedClient(FakeClient):
        def loop_start(self):
            reason = SimpleNamespace(is_failure=False)
            self.on_connect(self, None, None, reason, None)
            self.on_subscribe(self, None, 1, [reason] * len(TOPICS), None)
            self.on_message(self, None, SimpleNamespace(topic=TOPICS[0], payload=b'{}', retain=True))
            self.on_message(self, None, SimpleNamespace(topic=TOPICS[1], payload=b'{}', retain=False))
    async def run():
        transport = OpenF1Transport(config(monkeypatch), client_factory=RetainedClient)
        stream = transport.packets()
        assert (await anext(stream)).topic == TOPICS[1]
        await stream.aclose()
        metrics = transport.metrics.summary()
        assert metrics["callbacks"] == 2 and metrics["retained_ignored"] == 1
        assert metrics["enqueued"] == metrics["dequeued"] == 1
    asyncio.run(run())


def test_connection_rejection_does_not_claim_subscription(monkeypatch):
    async def run():
        transport = OpenF1Transport(config(monkeypatch), client_factory=lambda: FakeClient(rejected=True))
        with pytest.raises(TransportRejected):
            await anext(transport.packets())
        metrics = transport.metrics.summary()
        assert metrics["connection_rejections"] == 1
        assert metrics["connection_confirmations"] == metrics["subscription_confirmations"] == 0
    asyncio.run(run())


def test_overflow_is_counted_and_abandoned_queue_is_visible(monkeypatch):
    async def run():
        transport = OpenF1Transport(config(monkeypatch), client_factory=lambda: FakeClient(burst=3), capacity=1)
        with pytest.raises(TransportInterrupted):
            await anext(transport.packets())
        metrics = transport.metrics.summary()
        assert metrics["callbacks"] == 3
        assert metrics["overflow"] == 2
        assert metrics["enqueued"] == metrics["discarded_on_close"] == 1
        assert not metrics["dequeued"]
    asyncio.run(run())
