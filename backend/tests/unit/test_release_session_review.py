import asyncio
from datetime import timedelta

import pytest

from app.live.access import LiveAccessPolicy, SourceMode
from app.live.staging.config import StageConfig
from app.live.staging.provider_validation import preflight
from app.live.staging.session_review import Coverage, observe_run
from test_staging_config import stage_manifest


def test_complete_cadence_and_coverage():
    coverage = Coverage(179)
    for slot in range(1, 180):
        coverage.observe(slot, slot not in {1, 49, 50})
    result = coverage.summary()
    assert result["passed"] and result["ready_windows"] == 176 and result["max_consecutive_unready"] == 2


def test_missing_windows_and_outage_do_not_pass():
    coverage = Coverage(20)
    for slot in (1, *range(6, 21)):
        coverage.observe(slot, True)
    result = coverage.summary()
    assert not result["passed"] and result["missing_windows"] == 4 and result["max_consecutive_unready"] == 4
    with pytest.raises(ValueError):
        coverage.observe(20, True)
    other = Coverage(100)
    for slot in range(1, 101):
        other.observe(slot, not 50 <= slot <= 53)
    assert not other.summary()["passed"]


def test_sustained_preflight_requires_full_remaining_time():
    manifest = stage_manifest()
    config = StageConfig(manifest, SourceMode.PROVIDER, LiveAccessPolicy(True, "test"), "test")
    assert preflight(config, 1800, now=manifest.session.starts_at, session_review=True)["ready_for_connection_attempt"]
    for seconds in (900, 1799, 21601):
        with pytest.raises(ValueError):
            preflight(config, seconds, now=manifest.session.starts_at, session_review=True)
    with pytest.raises(ValueError):
        preflight(config, 1800, now=manifest.session.ends_at-timedelta(seconds=1799), session_review=True)


def test_early_completion_cannot_fill_missing_windows():
    async def done():
        return
    result = asyncio.run(observe_run(done(), lambda: True, seconds=30))
    assert not result["passed"] and result["observed_windows"] == 0
