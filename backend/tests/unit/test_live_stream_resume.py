from uuid import uuid4

from app.live.stream_broker import Selection, StreamBroker
from app.live.stream_contract import Cursor
from test_live_stream_state import setup_state


def test_resume_backfill_in_order_then_live_queue():
    state, events = setup_state()
    broker = StreamBroker(state)
    for event in events[:4]:
        broker.publish(event)
    sub, frames = broker.subscribe(Selection(), Cursor(epoch=state.epoch, sequence=1))
    assert [f.type for f in frames] == ["resume", "observation", "observation", "observation", "status"]
    assert [f.cursor.sequence for f in frames[1:-1]] == [2, 3, 4]
    broker.publish(events[4])
    assert sub.queue.get_nowait().cursor.sequence == 5


def test_stale_future_or_wrong_epoch_gets_authoritative_snapshot():
    state, events = setup_state(2)
    broker = StreamBroker(state)
    for obs in events:
        broker.publish(obs)
    for cursor in [Cursor(epoch=state.epoch, sequence=0), Cursor(epoch=state.epoch, sequence=100),
                   Cursor(epoch=uuid4(), sequence=state.sequence)]:
        sub, frames = broker.subscribe(Selection(), cursor)
        assert [f.type for f in frames] == ["snapshot"]
        assert frames[0].cursor == state.cursor
        broker.unsubscribe(sub)


def test_filtered_resume_can_be_empty_and_has_checkpoint():
    state, events = setup_state()
    broker = StreamBroker(state)
    for obs in events[:2]:
        broker.publish(obs)
    _, frames = broker.subscribe(Selection(drivers=frozenset({22})),
                                 Cursor(epoch=state.epoch, sequence=0))
    assert [f.type for f in frames] == ["resume", "status"]
    assert frames[-1].cursor.sequence == 2
