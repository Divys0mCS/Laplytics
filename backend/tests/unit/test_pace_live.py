from types import SimpleNamespace
from uuid import uuid4

from fastapi.testclient import TestClient

from app.config.settings import settings
from app.live.dashboard_fixture import dashboard_source
from app.live.normalization import normalize_record
from app.live.stream_runtime import FixtureRuntime
from app.main import app
from app.prediction.live import live_prediction

URL = "/api/v1/live/sessions/42/prediction"


def runtime_until(seconds, history_size=1024):
    runtime = FixtureRuntime(source=dashboard_source(speed=0), history_size=history_size)
    state = runtime.broker.state
    state.transition("running")
    for raw in runtime.source.records:
        obs = normalize_record(raw,runtime.source.manifest)
        if (obs.observed_at-runtime.source.manifest.session.starts_at).total_seconds()>seconds:
            break
        state.append(obs)
    return runtime


def test_only_current_completed_laps_and_epoch():
    runtime = runtime_until(21)
    state = runtime.broker.state
    result = live_prediction(state,22,1,state.epoch)
    assert result["status"]=="ready" and result["target_lap"]==2
    assert result["baseline_ms"]==20000 and result["history_count"]==1
    assert live_prediction(state,22,0,state.epoch)["status"]=="unavailable"
    assert live_prediction(state,22,1,uuid4())["status"]=="unavailable"
    assert live_prediction(state,44,1,state.epoch)["status"]=="unavailable"
    state.transition("completed")
    assert live_prediction(state,22,1,state.epoch)["status"]=="unavailable"


def test_bounded_history_and_missing_laps_fail_closed():
    state = runtime_until(21, history_size=1).broker.state
    assert live_prediction(state,22,1,state.epoch)["status"]=="unavailable"


def test_route_no_start_no_cache_production_gate(monkeypatch):
    monkeypatch.setattr(settings,"enable_live_fixture",True)
    monkeypatch.setattr(settings,"environment","test")
    with TestClient(app) as client:
        query = {"driver":22,"completed_laps":1,"epoch":str(uuid4())}
        assert client.get(URL,params=query).json()["reason"]=="stream_not_started"
        assert app.state.dashboard_runtime is None
        runtime = runtime_until(21)
        # Test state only: no producer task is spawned.
        app.state.dashboard_runtime=runtime
        query["epoch"]=str(runtime.broker.state.epoch)
        response=client.get(URL,params=query)
        assert response.status_code==200 and response.json()["status"]=="ready"
        assert response.headers["cache-control"]=="no-store"
        assert runtime.task is None
        assert client.get(URL,params=query|{"driver":99}).status_code==404
        assert client.get(URL,params=query|{"completed_laps":-1}).status_code==422
        monkeypatch.setattr(settings,"environment","production")
        assert client.get(URL,params=query).status_code==404
