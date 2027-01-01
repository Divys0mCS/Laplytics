from fastapi.testclient import TestClient
from app.config.settings import settings
from app.main import app


def test_historical_and_live_navigation_are_independent(monkeypatch):
    monkeypatch.setattr(settings, "environment", "production")
    monkeypatch.setattr(settings, "enable_live_fixture", False)
    with TestClient(app) as client:
        historical = client.get("/")
        live = client.get("/live.html")
        assert historical.status_code == live.status_code == 200
        assert 'href="/live.html"' in historical.text
        assert 'href="/" aria-current="page"' in historical.text
        assert 'href="/live.html" aria-current="page"' in live.text
        assert "Synthetic replay only" in live.text
        assert client.get("/live.js").status_code == 200
        assert client.get("/live.css").status_code == 200
        assert client.get("/api/v1/live/health").status_code == 404
        assert app.state.live_runtime is None


def test_prediction_endpoint_and_panel_removed_even_with_fixture_enabled(monkeypatch):
    monkeypatch.setattr(settings, "environment", "test")
    monkeypatch.setattr(settings, "enable_live_fixture", True)
    with TestClient(app) as client:
        assert client.get("/api/v1/live/sessions/42/prediction").status_code == 404
        page = client.get("/live.html")
        assert page.status_code == 200
        assert "forecast-title" not in page.text
        assert "live-prediction" not in client.get("/live.js").text
        assert client.get("/api/v1/live/sessions/42/health").status_code == 200
