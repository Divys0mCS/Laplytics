import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest

from app.ops.monitor import AlertWindow, ProbeResult, probe, read_health
from scripts.monitor_service import main


@pytest.fixture
def service():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/health":
                body, status, headers = b'{"status":"ok"}', 200, {}
            elif self.path == "/health/ready":
                body, status, headers = b'{"status":"ready","database":"healthy"}', 200, {}
            else:
                body, status, headers = self.server.reply
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            for key, value in headers.items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        thread.join(timeout=2)
        server.server_close()


def test_historical_probe_requires_liveness_and_database(service, monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:1")
    sample = probe("historical", service.server_port)
    assert sample.status == "healthy" and sample.reason == "historical_ready"
    assert main(["--port", str(service.server_port)]) == 0


@pytest.mark.parametrize(("body", "status", "reason"), [
    (b'{"status":"streaming","operational":{"ready_for_private_viewing":true,"reason":"current_observations"}}', 200, "stage_observations_current"),
    (b'{"status":"streaming","operational":{"classification":"private_historical_replay","ready_for_private_viewing":true,"reason":"current_observations"}}', 200, "stage_replay_observations_current"),
    (b'{"status":"streaming","last_receipt_age_ms":1}', 200, "stage_readiness_unknown"),
    (b'{"status":"streaming","operational":{"ready_for_private_viewing":false}}', 200, "stage_observations_not_ready"),
    (b'{"status":"completed"}', 200, "stage_finished"),
    (b'{"status":"retrying"}', 200, "stage_not_streaming"),
    (b'private-credential', 503, "http_error"),
    (b'not-json-private-credential', 200, "invalid_response"),
    (b' ' * 8193, 200, "invalid_response"),
])
def test_stage_probe_is_bounded_and_coarse(service, body, status, reason):
    service.reply = (body, status, {})
    result = probe("stage", service.server_port)
    assert result.reason == reason
    assert "private-credential" not in repr(result)


def test_probe_never_follows_redirect(service):
    service.reply = (b'{}', 302, {"Location": "/health"})
    assert probe("stage", service.server_port).reason == "http_error"


def test_probe_rejects_arbitrary_paths():
    with pytest.raises(ValueError):
        read_health(8000, "//example.com/secret")


def test_alert_transition_is_bounded_and_recovers():
    window = AlertWindow(3)
    good = ProbeResult("historical", "healthy", "historical_ready", 1)
    bad = ProbeResult("historical", "unavailable", "unreachable", 1)
    assert [window.observe(bad) for _ in range(100)] == ["none", "none", "alert"] + ["none"] * 97
    assert window.failures == 3
    assert window.observe(good) == "recovered"
    assert window.observe(good) == "none"
