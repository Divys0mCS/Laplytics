import asyncio

from app.live.stream_broker import Selection
from app.live.stream_runtime import FixtureRuntime


def test_single_producer_through_phase_two_ingestion():
    async def scenario():
        runtime = FixtureRuntime(speed=0)
        a, initial = runtime.broker.subscribe(Selection())
        b, _ = runtime.broker.subscribe(Selection())
        assert initial[0].status == "idle"
        task = runtime.start()
        assert runtime.start() is task
        await task
        assert (runtime.stats.received, runtime.stats.inserted, runtime.stats.duplicates) == (7, 6, 1)
        for sub in [a, b]:
            frames = [await sub.receive() for _ in range(8)]
            assert frames[0].status == "running" and frames[-1].status == "completed"
            assert [f.cursor.sequence for f in frames[1:-1]] == list(range(1, 7))
        assert runtime.start() is task
        await runtime.close()
        assert runtime.broker.client_count == 0
    asyncio.run(scenario())


def test_shutdown_cancels_producer_and_releases_subscriptions():
    async def scenario():
        runtime = FixtureRuntime(speed=0.01)
        sub, _ = runtime.broker.subscribe(Selection())
        task = runtime.start()
        await asyncio.sleep(0)
        await runtime.close()
        assert task.done()
        assert runtime.broker.state.status == "failed"
        assert await sub.receive() is None
    asyncio.run(scenario())


def test_fixture_failure_is_terminal():
    async def scenario():
        runtime = FixtureRuntime(speed=0)
        async def fail():
            raise RuntimeError("fixture failure")
            yield
        runtime.source.events = fail
        await runtime.start()
        assert runtime.broker.state.status == "failed"
        await runtime.close()
    asyncio.run(scenario())
