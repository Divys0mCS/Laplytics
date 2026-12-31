import asyncio

import pytest
from app.live.stream_broker import Selection, StreamBroker, StreamCapacity
from test_live_stream_state import setup_state


def test_subscriptions_filter_snapshot_and_updates():
    async def scenario():
        state, events = setup_state()
        broker = StreamBroker(state)
        broker.publish(events[0])
        alpha, first = broker.subscribe(Selection(drivers=frozenset({11})))
        beta, second = broker.subscribe(Selection(drivers=frozenset({22}), topics=frozenset({"car_data"})))
        assert len(first[0].observations) == 1
        assert not second[0].observations
        for event in events[1:]:
            broker.publish(event)
        assert [(await alpha.receive()).observation.channels.kind for _ in range(2)] == ["location", "car_data"]
        assert [(await beta.receive()).observation.driver_number for _ in range(2)] == [22, 22]
        assert alpha.queue.empty() and beta.queue.empty()
        broker.transition("completed")
        assert (await beta.receive()).status == "completed"
        broker.close()
        assert await alpha.receive() is None
        assert broker.client_count == 0
    asyncio.run(scenario())


def test_slow_client_isolated_from_fast_client():
    async def scenario():
        state, events = setup_state()
        broker = StreamBroker(state, queue_size=1)
        slow, _ = broker.subscribe(Selection())
        fast, _ = broker.subscribe(Selection())
        for event in events[:3]:
            broker.publish(event)
            assert (await fast.receive()).observation == event
        assert await slow.receive() is None
        assert broker.overflows == 1 and broker.client_count == 1
        broker.close()
    asyncio.run(scenario())


def test_subscription_admission():
    state, _ = setup_state()
    broker = StreamBroker(state, max_clients=1)
    with pytest.raises(ValueError):
        broker.subscribe(Selection(drivers=frozenset({999})))
    with pytest.raises(ValueError):
        broker.subscribe(Selection(topics=frozenset({"invalid"})))
    sub, _ = broker.subscribe(Selection())
    with pytest.raises(StreamCapacity):
        broker.subscribe(Selection())
    broker.unsubscribe(sub)
    broker.subscribe(Selection())
    assert broker.client_count == 1
