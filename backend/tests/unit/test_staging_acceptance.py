import asyncio
from datetime import timedelta

from fastapi.testclient import TestClient

from app.live.access import SourceMode
from app.live.dashboard_fixture import dashboard_source
from app.live.staging.config import StageConfig
from app.live.staging.demo import demo_packets
from app.live.staging.lifecycle import run_stage
from app.live.staging.state import StageState
from app.main import app
from test_staging_normalization import packet
from test_staging_config import stage_manifest


def test_complete_fixture_staging_with_bounded_memory():
    async def run():
        source=dashboard_source(speed=0)
        config=StageConfig(source.manifest,SourceMode.FIXTURE)
        state=StageState(config,trace_limit=32)
        await run_stage(config,lambda:demo_packets(source),state.consume,state.clear_current,state.report)
        result=state.snapshot(11,22)
        assert result["status"]=="completed" and result["diagnostics"]["invalid"]==0
        assert result["diagnostics"]["accepted"]>1000
        assert all(len(v)<=32 for v in state.traces.values())
        assert len(result["trace"])==32 and result["drivers"][0]["last_reported_lap"]["lap"]==2
    asyncio.run(run())


def test_many_samples_remain_bounded():
    manifest=stage_manifest("fixture:test")
    state=StageState(StageConfig(manifest,SourceMode.FIXTURE),trace_limit=50,lap_limit=20)
    for i in range(2000):
        state.consume(packet("v1/car_data",date=(manifest.session.starts_at+timedelta(milliseconds=i)).isoformat(),speed=200))
    assert len(state.traces[11])==50 and len(state.latest)==1 and state.accepted==2000


def test_deployed_app_never_mounts_private_stage():
    with TestClient(app) as client:
        assert client.get("/api/stage/manifest").status_code==404
        assert client.get("/assets/stage.js").status_code==404


def test_provider_run_budget_cannot_extend_past_declared_end():
    from app.live.staging.lifecycle import run_budget_seconds
    from app.live.access import LiveAccessPolicy
    manifest=stage_manifest()
    config=StageConfig(manifest,SourceMode.PROVIDER,LiveAccessPolicy(True,"test"),"test-token")
    assert run_budget_seconds(config,60,manifest.session.ends_at-timedelta(seconds=5))==5
    assert run_budget_seconds(config,60,manifest.session.ends_at)==0
