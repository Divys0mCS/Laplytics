"""Bounded loopback probes without credentials, body logging or automatic restarts."""
from dataclasses import dataclass
import json
from http.client import HTTPException
from time import monotonic
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

MAX_BODY = 8192


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


@dataclass(frozen=True)
class ProbeResult:
    service: str
    status: str
    reason: str
    duration_ms: int


def read_health(port, path, *, timeout=3.0):
    # The caller cannot supply arbitrary URLs, query strings, headers or proxies.
    if type(port) is not int or not 1024 <= port <= 65535 or path not in {
        "/health", "/health/ready", "/api/stage/health",
    } or not 0 < timeout <= 5:
        raise ValueError("Invalid loopback probe")
    opener = build_opener(ProxyHandler({}), NoRedirect())
    req = Request(f"http://127.0.0.1:{port}{path}", headers={"Accept": "application/json"})
    try:
        with opener.open(req, timeout=timeout) as response:
            if response.status != 200:
                return None, "http_error"
            if response.headers.get_content_type() != "application/json":
                return None, "invalid_response"
            body = response.read(MAX_BODY + 1)
            if len(body) > MAX_BODY:
                return None, "invalid_response"
            value = json.loads(body)
            return (value, None) if isinstance(value, dict) else (None, "invalid_response")
    except HTTPError as exc:
        exc.close()
        return None, "http_error"
    except (URLError, OSError, TimeoutError):
        return None, "unreachable"
    except (ValueError, UnicodeError, RecursionError, HTTPException):
        return None, "invalid_response"


def probe(service, port, *, reader=read_health, clock=monotonic):
    if service not in {"historical", "stage"}:
        raise ValueError("Unknown service")
    start = clock()
    def result(status, reason):
        return ProbeResult(service, status, reason, max(0, round((clock() - start) * 1000)))
    paths = ("/health", "/health/ready") if service == "historical" else ("/api/stage/health",)
    for path in paths:
        data, error = reader(port, path)
        if error or not isinstance(data, dict):
            return result("unavailable", error if error in {"http_error", "unreachable", "invalid_response"}
                          else "invalid_response")
        if path == "/health" and data.get("status") != "ok":
            return result("degraded", "liveness_not_ok")
        if path == "/health/ready" and (data.get("status") != "ready" or data.get("database") != "healthy"):
            return result("degraded", "database_not_ready")
        if path == "/api/stage/health":
            status = data.get("status")
            if status in {"stopped", "completed"}:
                return result("inactive", "stage_finished")
            if status in {"idle", "connecting", "retrying"}:
                return result("degraded", "stage_not_streaming")
            if status != "streaming":
                return result("degraded", "stage_not_streaming")
            quality = data.get("operational")
            if not isinstance(quality, dict):
                return result("degraded", "stage_readiness_unknown")
            if quality.get("ready_for_private_viewing") is not True or quality.get("reason") != "current_observations":
                return result("degraded", "stage_observations_not_ready")
            # This is private-stage coverage, never a real provider approval.
            return result("healthy", "stage_replay_observations_current"
                          if quality.get("classification") == "private_historical_replay"
                          else "stage_observations_current")
    return result("healthy", "historical_ready")


class AlertWindow:
    """Constant-memory consecutive failure/recovery transitions."""
    def __init__(self, threshold=3):
        if type(threshold) is not int or not 1 <= threshold <= 10:
            raise ValueError("Invalid alert threshold")
        self.threshold, self.failures, self.alerting = threshold, 0, False

    def observe(self, sample: ProbeResult):
        if sample.status == "healthy":
            self.failures = 0
            transition = "recovered" if self.alerting else "none"
            self.alerting = False
            return transition
        self.failures = min(self.threshold, self.failures + 1)
        if self.failures == self.threshold and not self.alerting:
            self.alerting = True
            return "alert"
        return "none"
