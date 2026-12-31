import asyncio
from fastapi.testclient import TestClient
from app.config.settings import settings
from app.live.dashboard_fixture import dashboard_source, circuit_geometry, SESSION_KEY, DURATION
from app.live.normalization import normalize_record
from app.live.stream_runtime import FixtureRuntime
from app.main import app
from test_live_stream_route import ORIGIN, receive_all


def test_original_fixture_is_deterministic_and_scope_matches_geometry():
    source = dashboard_source(speed=0)
    assert len(source.records) == (DURATION*4+1)*8 + (DURATION+1)*4
    assert source.records == dashboard_source(speed=0).records
    geometry = circuit_geometry()
    assert geometry["points"][0] == geometry["points"][-1]
    for raw in source.records:
        obs = normalize_record(raw, source.manifest)
        assert obs.session_key == SESSION_KEY
        if obs.channels.kind == "location":
            assert obs.channels.frame == geometry["frame"]


def test_dashboard_source_runs_to_completion_without_db():
    async def run():
        runtime = FixtureRuntime(source=dashboard_source(speed=0))
        await runtime.start()
        assert runtime.stats.inserted == len(runtime.source.records)
        assert runtime.broker.state.status == "completed"
        assert len(runtime.broker.state.snapshot().observations) == 12
        await runtime.close()
    asyncio.run(run())


def test_dashboard_session_is_separate_and_gated(monkeypatch):
    monkeypatch.setattr(settings, "enable_live_fixture", True)
    monkeypatch.setattr(settings, "environment", "test")
    monkeypatch.setattr("app.api.routes.live_stream.dashboard_source", lambda: dashboard_source(speed=0))
    # Large enough queue for a zero-speed fixture, avoiding deliberate overflow.
    monkeypatch.setattr("app.api.routes.live_stream.FixtureRuntime", lambda **kwargs: FixtureRuntime(queue_size=1024,**kwargs))
    with TestClient(app) as client:
        path=f"/api/v1/live/sessions/{SESSION_KEY}"
        assert client.get(path+"/circuit").json()["mode"] == "fixture"
        assert client.get(path+"/health").json()["started"] is False
        with client.websocket_connect(path+"/ws",headers=ORIGIN) as ws:
            frames=receive_all(ws)
        assert frames[0]["manifest"]["session"]["session_key"]==SESSION_KEY
        assert frames[-1]["status"]=="completed"
        assert app.state.live_runtime is None
        assert client.get(path+"/health").json()["status"]=="completed"
    monkeypatch.setattr(settings, "environment", "production")
    with TestClient(app) as client:
        assert client.get(path+"/circuit").status_code==404
        assert client.get(path+"/health").status_code==404
