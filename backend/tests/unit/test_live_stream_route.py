from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
import pytest

from app.config.settings import settings
from app.main import app
from app.live.stream_runtime import FixtureRuntime

URL = "/api/v1/live/sessions/1/ws"
ORIGIN = {"origin": "http://localhost:8000"}


@pytest.fixture
def fixture_enabled(monkeypatch):
    monkeypatch.setattr(settings, "enable_live_fixture", True)
    monkeypatch.setattr(settings, "environment", "test")
    monkeypatch.setattr(settings, "live_fixture_origins", ORIGIN["origin"])
    monkeypatch.setattr("app.api.routes.live_stream.FixtureRuntime", lambda: FixtureRuntime(speed=0))


def receive_all(ws):
    frames = []
    while True:
        try:
            frames.append(ws.receive_json())
        except WebSocketDisconnect as exc:
            assert exc.code == 1000
            return frames


def test_fixture_route_and_late_snapshot(fixture_enabled):
    with TestClient(app) as client:
        assert app.state.live_runtime is None
        with client.websocket_connect(URL, headers=ORIGIN) as ws:
            frames = receive_all(ws)
        assert frames[0]["type"] == "snapshot"
        assert frames[0]["mode"] == "fixture"
        assert frames[-1]["status"] == "completed"
        updates = [f for f in frames if f["type"] == "observation"]
        assert [f["cursor"]["sequence"] for f in updates] == list(range(1, 7))
        with client.websocket_connect(URL + "?drivers=22&topics=car_data", headers=ORIGIN) as ws:
            late = receive_all(ws)
        assert len(late) == 1 and late[0]["status"] == "completed"
        assert len(late[0]["observations"]) == 1
        assert late[0]["observations"][0]["observation"]["driver_number"] == 22
        assert app.state.live_runtime.active_sockets == 0
        assert client.get("/health").json() == {"status": "ok"}
        assert client.get("/").status_code == 200
    assert app.state.live_runtime is None


@pytest.mark.parametrize("path,headers", [
    (URL, {}), (URL, {"origin": "https://untrusted.example"}),
    (URL + "?drivers=999", ORIGIN), (URL + "?drivers=1&drivers=2", ORIGIN),
    (URL + "?unknown=x", ORIGIN), (URL + "?after=1", ORIGIN),
    (URL + "?topics=other", ORIGIN), ("/api/v1/live/sessions/2/ws", ORIGIN),
])
def test_rejected_admission(fixture_enabled, path, headers):
    with TestClient(app) as client:
        with pytest.raises(WebSocketDisconnect) as error:
            with client.websocket_connect(path, headers=headers):
                pass
        assert error.value.code == 1008
        if app.state.live_runtime:
            assert app.state.live_runtime.task is None


@pytest.mark.parametrize("production", [True, False])
def test_disabled_or_production(monkeypatch, production):
    monkeypatch.setattr(settings, "enable_live_fixture", production)
    monkeypatch.setattr(settings, "environment", "production" if production else "test")
    with TestClient(app) as client:
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect(URL, headers=ORIGIN):
                pass
        assert app.state.live_runtime is None
