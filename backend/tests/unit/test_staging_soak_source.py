import asyncio

import pytest

from app.live.staging.lifecycle import run_stage
from app.live.staging.soak_source import SoakSpec, SyntheticSoak
from app.live.staging.state import StageState


def test_generated_soak_counts_and_resumes_without_backfill():
    async def run():
        source = SyntheticSoak(SoakSpec(seconds=70, drivers=4, hz=4, gaps=(10, 20)))
        state = StageState(source.config, trace_limit=24, lap_limit=2)
        await run_stage(source.config, source.packets, state.consume, state.clear_current, state.report,
                        sleep=lambda _: asyncio.sleep(0))
        assert state.report.status == "completed"
        assert state.report.gap_count == source.skipped_ticks == 2
        assert state.report.attempts == 3 and state.report.retries == 2
        assert source.next_tick == 280
        assert state.report.received == source.emitted
        assert state.report.invalid == source.injected_invalid == 11
        assert state.duplicates == source.injected_duplicates == 11
        assert state.conflicts == source.injected_conflicts == 11
        assert state.stale == source.injected_stale == 11
        assert state.accepted + state.duplicates + state.conflicts + state.stale + state.report.invalid == source.emitted
        assert all(len(t) == 24 for t in state.traces.values())
        assert set(state.laps) == {1, 2, 3, 4}
        assert state.laps[1][1].duration_ms == 60000
    asyncio.run(run())


@pytest.mark.parametrize("kwargs", [
    {"seconds": 0}, {"seconds": 14401}, {"seconds": True}, {"drivers": 25},
    {"hz": 11}, {"gaps": (0,)}, {"gaps": (60,)}, {"gaps": (3, 2)},
    {"gaps": (2, 2)}, {"gaps": (1, 2, 3, 4)}, {"real_time": 1},
])
def test_soak_limits(kwargs):
    with pytest.raises(ValueError):
        SoakSpec(**kwargs)


def test_generation_is_lazy_and_single_consumer():
    async def run():
        source = SyntheticSoak(SoakSpec(seconds=14400, drivers=24, hz=10))
        first = source.packets()
        assert source.emitted == 0
        await anext(first)
        assert source.emitted == 1
        other = source.packets()
        with pytest.raises(RuntimeError):
            await anext(other)
        await first.aclose()
    asyncio.run(run())
