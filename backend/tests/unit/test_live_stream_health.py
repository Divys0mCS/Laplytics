from fastapi.testclient import TestClient

from app.config.settings import settings
from app.main import app
from app.live.stream_broker import Selection, StreamBroker
from test_live_stream_state import setup_state
from test_live_stream_route import fixture_enabled, URL, ORIGIN, receive_all


def test_diagnostics_bound_and_liveness():
    state, events = setup_state(2)
    broker = StreamBroker(state, queue_size=1)
    assert broker.diagnostics()["last_publish_age_ms"] is None
    broker.subscribe(Selection())
    for event in events:
        broker.publish(event)
    metrics = broker.diagnostics()
    assert metrics["history_limit"] == metrics["history_retained"] == 2
    assert metrics["slow_client_drops"] == 1
    assert metrics["duplicates"] == 1
    assert metrics["last_publish_age_ms"] >= 0


def test_health_does_not_start_and_reports_fixture_stats(fixture_enabled):
    with TestClient(app) as client:
        assert client.get("/api/v1/live/health").json() == {
            "mode": "fixture", "status": "idle", "started": False}
        assert app.state.live_runtime is None
        with client.websocket_connect(URL, headers=ORIGIN) as ws:
            receive_all(ws)
        result = client.get("/api/v1/live/health").json()
        assert result["status"] == "completed"
        assert result["ingestion"]["received"] == 7
        assert result["stream"]["sequence"] == 6
        assert result["stream"]["subscribers"] == result["active_sockets"] == 0


def test_health_is_disabled_in_production(monkeypatch):
    monkeypatch.setattr(settings, "environment", "production")
    monkeypatch.setattr(settings, "enable_live_fixture", True)
    with TestClient(app) as client:
        assert client.get("/api/v1/live/health").status_code == 404
