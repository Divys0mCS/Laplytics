"""No bundled or redistributed branded assets; exercise only private serving gates."""
from fastapi.testclient import TestClient

from app import ui_assets
from app.config.settings import settings, validate_runtime_settings
from app.main import app
import pytest


def test_private_car_availability_and_serving(tmp_path, monkeypatch):
    monkeypatch.setattr(ui_assets, "PRIVATE_MODELS", tmp_path)
    model = tmp_path / ui_assets.MODEL_NAME
    model.write_bytes(b"test-only bytes")
    poster = tmp_path / ui_assets.POSTER_NAME
    poster.write_bytes(b"test-only preview bytes")
    monkeypatch.setattr(settings, "environment", "test")
    monkeypatch.setattr(settings, "enable_private_car_model", False)

    endpoint = "/api/v1/ui/car-model"
    path = f"/assets/models/{ui_assets.MODEL_NAME}"
    with TestClient(app, base_url="http://127.0.0.1") as client:
        assert client.get(endpoint).json() == {"available": False, "poster": False}
        assert client.get(path).status_code == 404
        monkeypatch.setattr(settings, "enable_private_car_model", True)
        assert client.get(endpoint).json() == {"available": True, "poster": True}
        response = client.get(path)
        assert response.status_code == 200
        assert response.content == model.read_bytes()
        assert response.headers["content-type"] == "model/gltf-binary"
        assert response.headers["cache-control"] == "private, no-store"
        assert response.headers["cross-origin-resource-policy"] == "same-origin"
        assert client.get(f"/assets/models/{ui_assets.POSTER_NAME}").content == poster.read_bytes()
        assert client.get("/assets/models/anything.glb").status_code == 404
        assert client.get(path, headers={"sec-fetch-site": "cross-site"}).status_code == 404
        assert client.get(path, headers={"host": "public.example.com"}).status_code == 404
        monkeypatch.setattr(settings, "environment", "production")
        assert client.get(endpoint).json() == {"available": False, "poster": False}
        assert client.get(path).status_code == 404
        monkeypatch.setattr(settings, "environment", "test")
        model.unlink()
        assert client.get(endpoint).json() == {"available": False, "poster": False}
        assert client.get(path).status_code == 404


def test_production_model_opt_in_rejected():
    config = settings.model_copy(update={
        "environment":"production", "enable_private_car_model": True,
        "secret_key":"example-safe-test-secret-0123456789ABC",
    })
    with pytest.raises(ValueError, match="private car model"):
        validate_runtime_settings(config)
