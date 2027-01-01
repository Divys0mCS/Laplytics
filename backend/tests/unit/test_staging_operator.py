import pytest
from fastapi.testclient import TestClient

from app.live.staging.server import create_stage_app
from app.live.staging.soak_source import SoakSpec, SyntheticSoak
from app.live.staging.transport import TransportRejected
from scripts.run_live_stage import main

BASE = "http://127.0.0.1:8765"


def test_health_local_only_and_terminal_status():
    source = SyntheticSoak(SoakSpec(seconds=1, drivers=1))
    app = create_stage_app(source.config, source.packets, interval=.1)
    with TestClient(app, base_url=BASE, client=("127.0.0.1", 40000)) as client:
        with client.websocket_connect("ws://127.0.0.1:8765/api/stage/ws?driver=1", headers={"origin": BASE}) as ws:
            for _ in range(30):
                row = ws.receive_json()
                if row["status"] == "completed":
                    break
            assert row["status"] == "completed"
        health = client.get("/api/stage/health")
        assert health.status_code == 200 and health.headers["cache-control"] == "no-store"
        assert health.json()["stop_reason"] == "source_exhausted"
        assert health.json()["received"] == source.emitted
        ready = client.get("/api/stage/ready")
        assert ready.status_code == 503
        assert ready.json()["classification"] == "synthetic_only"
        assert not ready.json()["ready_for_private_viewing"]
        assert ready.json()["reason"] == "inactive"
        assert "_started_at" not in health.json()
        assert client.get("/api/stage/health", headers={"origin":"https://wrong.example"}).status_code == 403


def test_failed_health_is_unavailable_without_exception_details():
    config = SyntheticSoak(SoakSpec(seconds=1, drivers=1)).config
    async def rejected():
        raise TransportRejected("secret")
        yield
    app = create_stage_app(config, rejected, interval=.1)
    with TestClient(app, base_url=BASE, client=("127.0.0.1", 40000)) as client:
        with client.websocket_connect("ws://127.0.0.1:8765/api/stage/ws?driver=1", headers={"origin": BASE}) as ws:
            assert ws.receive_json()["status"] == "failed"
        result = client.get("/api/stage/health")
        assert result.status_code == 503
        assert result.json()["stop_reason"] == "transport_rejected" and "secret" not in result.text


def test_soak_cli_requires_explicit_mode(monkeypatch):
    launched = []
    monkeypatch.setattr("scripts.run_live_stage.uvicorn.run", lambda app, **kwargs: launched.append((app, kwargs)))
    main(["--mode", "soak", "--soak-seconds", "2", "--soak-drivers", "3", "--gap-at", "1"])
    app, kwargs = launched[0]
    assert app.state.stage.config.manifest.session.source == "fixture:soak-v1"
    assert len(app.state.stage.config.manifest.drivers) == 3
    assert kwargs["host"] == "127.0.0.1" and kwargs["proxy_headers"] is False
    for args in (["--mode", "fixture", "--soak-seconds", "2"],
                 ["--mode", "soak", "--soak-drivers", "0"],
                 ["--mode", "soak", "--confirm-private-authorization"]):
        with pytest.raises(SystemExit) as exc:
            main(args)
        assert exc.value.code == 2
    assert len(launched) == 1
