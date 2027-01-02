"""Authorization, protocol and capture acceptance; never contact upstream."""
import asyncio
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import json
import os

import httpx
import pytest

from app.live.access import LiveAccessPolicy, SourceMode
from app.live.discovery import discover_session
from app.live.ingestion import RawEvent
from app.live.signalr_adapter import SignalREnvelope, decode_message
from app.live.signalr_fixture import fixture_envelope
from app.live.staging.config import SIGNALR_SOURCE, StageConfig, signalr_config
from app.live.staging.lifecycle import run_stage
from app.live.staging.providers import BufferedProvider
from app.live.staging.signalr_capture import SignalRCapture, read_signalr_capture
from app.live.staging.signalr_live import LocalSignalRTransport, HUB_HTTPS, HUB_WSS, RECORD_SEPARATOR
from app.live.staging.signalr_provider import LocalLiveSignalRProvider
from app.live.staging.state import StageState
from app.live.staging.transport import TransportRejected, TransportInterrupted
from scripts import run_ingestion_stage, verify_signalr_capture


def config(*, persist=False):
    now = datetime.now(timezone.utc)
    manifest = discover_session(SIGNALR_SOURCE, [{
        "session_key": 123, "meeting_key": 12, "session_name": "Simulated session",
        "date_start": (now-timedelta(minutes=1)).isoformat(),
        "date_end": (now+timedelta(minutes=5)).isoformat(),
    }], [{"session_key": 123, "driver_number": 11, "full_name": "Example Driver"}], session_key=123)
    return StageConfig(manifest, SourceMode.PROVIDER,
                       LiveAccessPolicy(True, "mock approval", persist),
                       "fake-bearer", local_signalr_enabled=True)


def manifest_file(tmp_path, c):
    path = tmp_path / "manifest.json"
    path.write_text(c.manifest.model_dump_json())
    return path


def example_envelope(topic="car_data", driver=11):
    now = datetime.now(timezone.utc)
    fields = ({"speed": 123, "throttle": 0, "brake": 0, "n_gear": 4, "rpm": 8000}
              if topic == "car_data" else {"x": 10, "y": 20, "z": 0})
    raw = RawEvent(topic, {"driver_number": driver, "date": now.isoformat(), **fields})
    return fixture_envelope(raw, received_at=now)


def wire(*messages):
    return "".join(json.dumps(message) + RECORD_SEPARATOR for message in messages)


def feed(envelope):
    return {"type": 1, "target": "feed",
            "arguments": [envelope.topic, envelope.compressed_payload, "provider delivery time"]}


def completion(**fields):
    return {"type": 3, "invocationId": "1", **fields}


class FakeSocket:
    def __init__(self, chunks):
        self.chunks = iter(chunks)
        self.sent = []
        self.closed = False
        self.options = None

    def factory(self, url, **options):
        assert url == HUB_WSS + "?id=private-connection"
        self.options = options
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        self.closed = True

    async def recv(self):
        try:
            return next(self.chunks)
        except StopIteration:
            await asyncio.sleep(120)

    async def send(self, data):
        self.sent.append(json.loads(data.rstrip(RECORD_SEPARATOR)))


def fake_http(requests, *, status=200, negotiate=None):
    def respond(request):
        requests.append(request)
        assert request.headers["authorization"] == "Bearer fake-bearer"
        assert str(request.url).startswith(HUB_HTTPS + "/negotiate")
        if request.method == "OPTIONS":
            return httpx.Response(204, headers={"set-cookie": "AWSALBCORS=affinity; Secure; Path=/"})
        assert request.method == "POST"
        assert request.url.params["negotiateVersion"] == "1"
        assert request.headers["cookie"] == "AWSALBCORS=affinity"
        return httpx.Response(status, json=negotiate if negotiate is not None else {
            "negotiateVersion": 1, "connectionId": "ignored",
            "connectionToken": "private-connection",
            "availableTransports": [{"transport": "WebSockets", "transferFormats": ["Text"]}],
        })

    def factory(**options):
        assert options["verify"] is True and options["follow_redirects"] is False
        assert options["trust_env"] is False
        return httpx.AsyncClient(transport=httpx.MockTransport(respond), **options)

    return factory


def test_default_disabled_and_explicit_authorization(tmp_path):
    c = config()
    path = manifest_file(tmp_path, c)
    env = {"SIGNALR_ACCESS_TOKEN": c.token, "LAPLYTICS_SIGNALR_APPROVAL_REFERENCE": "mock"}
    # Disabled before even attempting to open a manifest.
    with pytest.raises(ValueError, match="disabled"):
        signalr_config(tmp_path / "absent.json", confirm_private_authorization=True, env=env)
    env["ENABLE_LOCAL_LIVE_SIGNALR"] = "true"
    with pytest.raises(ValueError, match="authorization"):
        signalr_config(path, confirm_private_authorization=False, env=env)
    for key in ("SIGNALR_ACCESS_TOKEN", "LAPLYTICS_SIGNALR_APPROVAL_REFERENCE"):
        with pytest.raises(ValueError):
            signalr_config(path, confirm_private_authorization=True, env=env | {key: ""})
    enabled = signalr_config(path, confirm_private_authorization=True, env=env)
    assert enabled.manifest == c.manifest and enabled.local_signalr_enabled is True
    assert not enabled.policy.persistence_approved
    assert c.token not in repr(enabled)
    with pytest.raises(ValueError):
        LocalSignalRTransport(replace(c, local_signalr_enabled=False))
    with pytest.raises(ValueError):
        SignalRCapture(enabled, tmp_path / "denied")
    assert not (tmp_path / "denied").exists()
    with pytest.raises(ValueError):
        signalr_config(path, confirm_private_authorization=True, env=env,
                       now=c.manifest.session.ends_at + timedelta(seconds=1))


def test_handshake_subscription_fragments_and_close():
    c = config()
    car, pos = example_envelope(), example_envelope("location")
    # A feed can race the subscription completion; retain the receipt,
    # handle coalesced records and a split text record.
    first = wire({}, feed(car), completion(), {"type": 6})
    last = wire(feed(pos), {"type": 7, "allowReconnect": True})
    socket = FakeSocket([first, last[:10], last[10:]])
    requests = []
    transport = LocalSignalRTransport(c, http_factory=fake_http(requests), socket_factory=socket.factory)

    async def run():
        stream = transport.envelopes()
        a, b = await anext(stream), await anext(stream)
        assert a.compressed_payload == car.compressed_payload
        assert b.compressed_payload == pos.compressed_payload
        assert all(e.received_at.utcoffset() is not None for e in (a, b))
        assert decode_message(a, c.manifest)[0].payload["speed"] == 123
        assert decode_message(b, c.manifest)[0].payload["x"] == 10
        with pytest.raises(TransportInterrupted):
            await anext(stream)

    asyncio.run(run())
    assert socket.closed
    assert socket.sent == [{"protocol": "json", "version": 1},
        {"type": 1, "invocationId": "1", "target": "Subscribe", "arguments": [["CarData.z", "Position.z"]]},
        {"type": 6}]
    assert socket.options["additional_headers"] == {"authorization": "Bearer fake-bearer",
                                                      "cookie": "AWSALBCORS=affinity"}
    assert len(requests) == 2
    assert transport.diagnostics()["subscriptions"] == 1
    assert "private-connection" not in str(transport.diagnostics())


@pytest.mark.parametrize("status,negotiate", [(401, None), (403, None),
    (200, {"url": "https://elsewhere.invalid", "accessToken": "secret"})])
def test_rejected_negotiation_never_connects_socket(status, negotiate):
    def forbidden(*args, **kwargs):
        pytest.fail("socket must not be opened")
    transport = LocalSignalRTransport(config(), http_factory=fake_http([], status=status, negotiate=negotiate),
                                      socket_factory=forbidden)
    async def run():
        with pytest.raises(TransportRejected):
            await anext(transport.envelopes())
    asyncio.run(run())


def test_subscription_error_and_cancellation():
    c = config()
    async def run():
        socket = FakeSocket([wire({}, completion(error="private error"))])
        stream = LocalSignalRTransport(c, http_factory=fake_http([]), socket_factory=socket.factory).envelopes()
        with pytest.raises(TransportRejected, match="subscription rejected"):
            await anext(stream)
        assert socket.closed
        socket = FakeSocket([wire({}, completion())])
        stream = LocalSignalRTransport(c, http_factory=fake_http([]), socket_factory=socket.factory).envelopes()
        task = asyncio.create_task(anext(stream))
        for _ in range(10):
            await asyncio.sleep(0)
            if len(socket.sent) == 2:
                break
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert socket.closed
    asyncio.run(run())


class InjectedTransport:
    def __init__(self, envelopes):
        self.data = envelopes
        self.closed = False
    async def envelopes(self):
        try:
            for item in self.data:
                yield item
        finally:
            self.closed = True
    def diagnostics(self):
        return {"mock": 1}


def test_provider_and_capture_roundtrip(tmp_path, capsys):
    c = config(persist=True)
    car, pos = example_envelope(), example_envelope("location")
    transport = InjectedTransport([car, SignalREnvelope("CarData.z", "invalid", car.received_at),
                                  example_envelope(driver=12), pos])
    capture = SignalRCapture(c, tmp_path)
    provider = BufferedProvider(LocalLiveSignalRProvider(c, transport=transport, capture=capture))
    state = StageState(c)
    asyncio.run(run_stage(c, provider.frames, state.consume, state.clear_current, state.report, max_seconds=2))
    assert state.accepted == 2 and state.report.invalid == 2
    assert state.latest[(11, "car_data")].channels.speed_kph == 123
    assert state.latest[(11, "location")].source == SIGNALR_SOURCE
    assert transport.closed
    path, = tmp_path.glob("*.signalr.jsonl")
    assert "fake-bearer" not in path.read_text() and "mock approval" not in path.read_text()
    if os.name != "nt":
        assert path.stat().st_mode & 0o777 == 0o600
    with read_signalr_capture(path) as (manifest, records):
        assert manifest == c.manifest
        assert list(records) == [car, pos]
    verify_signalr_capture.main([str(path), "--confirm-private-authorization"])
    assert "Validated 2 envelopes and 2 observations" in capsys.readouterr().out
    assert provider.diagnostics()["transport"]["capture"]["recorded"] == 2
    # A reconnection makes a new file, not an overwrite.
    with capture.attempt() as record:
        record(car)
    assert len(list(tmp_path.glob("*.signalr.jsonl"))) == 2


def test_capture_corruption_and_size_limit(tmp_path):
    c = config(persist=True)
    capture = SignalRCapture(c, tmp_path, max_bytes=1)
    with pytest.raises(TransportRejected, match="limit"):
        with capture.attempt():
            pass
    capture = SignalRCapture(c, tmp_path)
    with capture.attempt() as record:
        record(example_envelope())
    path = next(p for p in tmp_path.glob("*.signalr.jsonl") if p.stat().st_size > 0)
    with path.open("ab") as file:
        file.write(b'{"topic":"CarData.z"')
    with pytest.raises(ValueError, match="incomplete"):
        with read_signalr_capture(path) as (_, records):
            list(records)


def test_cli_flags_and_no_network_when_disabled(tmp_path, monkeypatch):
    c = config()
    path = manifest_file(tmp_path, c)
    calls = []
    monkeypatch.setattr(run_ingestion_stage.uvicorn, "run", lambda app, **kw: calls.append((app, kw)))
    monkeypatch.setenv("INGESTION_MODE", "authorized_live")
    monkeypatch.delenv("ENABLE_LOCAL_LIVE_SIGNALR", raising=False)
    monkeypatch.setenv("SIGNALR_ACCESS_TOKEN", c.token)
    monkeypatch.setenv("LAPLYTICS_SIGNALR_APPROVAL_REFERENCE", "mock")
    opts = ["--manifest", str(path), "--confirm-private-authorization"]
    with pytest.raises(SystemExit):
        run_ingestion_stage.main(opts)
    assert not calls
    monkeypatch.setenv("ENABLE_LOCAL_LIVE_SIGNALR", "true")
    with pytest.raises(SystemExit):
        run_ingestion_stage.main(opts + ["--record-signalr"])
    assert not calls
    run_ingestion_stage.main(opts)
    app, kwargs = calls[-1]
    assert app.state.stage.config.manifest == c.manifest
    assert kwargs["host"] == "127.0.0.1" and kwargs["proxy_headers"] is False
    run_ingestion_stage.main(["--fixture"])
    assert calls[-1][0].state.stage.config.mode == SourceMode.FIXTURE


def test_recording_preserves_transport_retry_and_gap_accounting(tmp_path):
    c = config(persist=True)
    class Interrupted(InjectedTransport):
        async def envelopes(self):
            yield example_envelope()
            raise TransportInterrupted("mock socket loss")
    capture = SignalRCapture(c, tmp_path)
    provider = BufferedProvider(LocalLiveSignalRProvider(c, transport=Interrupted([]), capture=capture))
    state = StageState(c)
    async def fast_sleep(_):
        pass
    asyncio.run(run_stage(c, provider.frames, state.consume, state.clear_current, state.report,
                          max_retries=1, max_seconds=2, sleep=fast_sleep))
    assert state.report.gap_count == 2 and state.report.retries == 1
    assert state.report.stop_reason == "retry_budget_exhausted"
    assert len(list(tmp_path.glob("*.signalr.jsonl"))) == 2


def test_real_loopback_websocket_with_mock_negotiation():
    """Exercise the actual asyncio websocket framing and close path locally."""
    from websockets.asyncio.server import serve
    from websockets.asyncio.client import connect

    async def run():
        c = config()
        car = example_envelope()
        sent = []
        async def handler(socket):
            sent.append(json.loads((await socket.recv()).rstrip(RECORD_SEPARATOR)))
            await socket.send(wire({}))
            sent.append(json.loads((await socket.recv()).rstrip(RECORD_SEPARATOR)))
            await socket.send(wire(completion(result={car.topic: car.compressed_payload})))
            await socket.wait_closed()

        async with serve(handler, "127.0.0.1", 0) as server:
            port = server.sockets[0].getsockname()[1]
            def socket_factory(url, **kwargs):
                assert url == HUB_WSS + "?id=private-connection"
                return connect(f"ws://127.0.0.1:{port}", **kwargs)
            transport = LocalSignalRTransport(c, http_factory=fake_http([]), socket_factory=socket_factory)
            stream = transport.envelopes()
            async with asyncio.timeout(2):
                envelope = await anext(stream)
                assert envelope.compressed_payload == car.compressed_payload
                await stream.aclose()
            assert sent[0]["protocol"] == "json" and sent[1]["target"] == "Subscribe"
    asyncio.run(run())
