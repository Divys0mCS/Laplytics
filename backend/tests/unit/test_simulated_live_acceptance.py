import asyncio

from app.live.staging.simulated_acceptance import simulated_live_trial


def test_wall_clock_loopback_four_viewers_and_recovery():
    report=asyncio.run(simulated_live_trial(seconds=4,drivers=4,hz=4,gaps=(2,)))
    assert report["passed"]
    assert all(report["checks"].values())
    assert report["wall_seconds"]>=3.8
    assert len(report["viewers"])==4
    assert not report["provider_connection_verified"]
