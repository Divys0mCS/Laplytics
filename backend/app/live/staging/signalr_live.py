"""Optional authenticated SignalR Core JSON/WebSocket transport.

Only the standalone private stage constructs this transport. It subscribes to
the two compressed topics supported by the unchanged offline decoder.
"""
import asyncio
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import json
import logging
from time import monotonic
from urllib.parse import urlencode

import httpx
from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed, InvalidHandshake, InvalidStatus

from app.live.access import SourceMode
from app.live.signalr_adapter import MAX_BASE64_CHARS, TOPICS, SignalREnvelope
from app.live.staging.config import SIGNALR_SOURCE, StageConfig
from app.live.staging.normalize import unique_fields, reject_constant
from app.live.staging.transport import TransportInterrupted, TransportRejected

HUB_HTTPS = "https://livetiming.formula1.com/signalrcore"
HUB_WSS = "wss://livetiming.formula1.com/signalrcore"
RECORD_SEPARATOR = "\x1e"
SUBSCRIBE_ID = "1"
# Bound both websocket reassembly and negotiation response; no unbounded callbacks.
MAX_WIRE_BYTES = 2 * 1024 * 1024
MAX_NEGOTIATE_BYTES = 64 * 1024


class NoRedirectConnect(connect):
    """Never forward a supplied bearer or affinity cookie to a redirect target."""
    def process_redirect(self, exc):
        return exc


# websocket debug logging can expose authorization headers and exact data.
_socket_logger = logging.getLogger(__name__ + ".wire")
_socket_logger.disabled = True


def _json(raw):
    try:
        value = json.loads(raw, object_pairs_hook=unique_fields, parse_constant=reject_constant)
        if not isinstance(value, dict):
            raise ValueError
        return value
    except (ValueError, TypeError, RecursionError, UnicodeError):
        raise TransportRejected("Invalid SignalR protocol object") from None


def _status(status):
    if status in (408, 429) or status >= 500:
        raise TransportInterrupted("SignalR service temporarily unavailable")
    if not 200 <= status < 300:
        raise TransportRejected("SignalR service rejected connection")


async def _negotiate(config, *, http_factory=httpx.AsyncClient):
    """TLS preflight and bounded Core negotiation using an existing bearer."""
    headers = {"Authorization": "Bearer " + config.token}
    try:
        async with http_factory(headers=headers, timeout=10, follow_redirects=False,
                                trust_env=False, verify=True) as client:
            # The upstream uses load-balancer affinity; preserve only cookies
            # returned for the exact hub. No login or unauthenticated fallback.
            async with client.stream("OPTIONS", HUB_HTTPS + "/negotiate") as response:
                _status(response.status_code)
            async with client.stream("POST", HUB_HTTPS + "/negotiate",
                                     params={"negotiateVersion": 1}) as response:
                _status(response.status_code)
                raw = bytearray()
                async for chunk in response.aiter_bytes(chunk_size=8192):
                    raw.extend(chunk)
                    if len(raw) > MAX_NEGOTIATE_BYTES:
                        raise TransportRejected("SignalR negotiation exceeds limit")
                data = _json(raw)
            if "error" in data or "url" in data or "accessToken" in data:
                raise TransportRejected("SignalR negotiation rejected or redirected")
            version = data.get("negotiateVersion", 0)
            if type(version) is not int or version not in (0, 1):
                raise TransportRejected("Unsupported SignalR negotiation version")
            connection_id = data.get("connectionToken" if version == 1 else "connectionId")
            transports = data.get("availableTransports")
            if (not isinstance(connection_id, str) or not 0 < len(connection_id) <= 8192
                or not isinstance(transports, list)
                or not any(isinstance(t, dict) and t.get("transport") == "WebSockets"
                           and isinstance(t.get("transferFormats"), list)
                           and "Text" in t["transferFormats"] for t in transports)):
                raise TransportRejected("SignalR WebSocket negotiation unavailable")
            # Derive a correctly scoped Cookie header from the same HTTPS URL.
            request = client.build_request("GET", HUB_HTTPS)
            return HUB_WSS + "?" + urlencode({"id": connection_id}), dict(request.headers.items())
    except httpx.RequestError:
        raise TransportInterrupted("SignalR negotiation interrupted") from None


class _Records:
    """Pull-based framing: preserves coalesced messages and bounds partial ones."""
    def __init__(self, socket):
        self.socket = socket
        self.pending = ""
        self.receipt = None

    async def next(self):
        while RECORD_SEPARATOR not in self.pending:
            chunk = await self.socket.recv()
            if not isinstance(chunk, str) or len(self.pending) + len(chunk) > MAX_WIRE_BYTES:
                raise TransportRejected("Invalid or oversized SignalR text frame")
            self.pending += chunk
            self.receipt = datetime.now(timezone.utc)
        raw, self.pending = self.pending.split(RECORD_SEPARATOR, 1)
        return _json(raw), self.receipt


async def _send(socket, value):
    await socket.send(json.dumps(value, separators=(",", ":")) + RECORD_SEPARATOR)


@dataclass
class SignalRLiveMetrics:
    attempts: int = 0
    handshakes: int = 0
    subscriptions: int = 0
    envelopes: int = 0
    ignored: int = 0
    malformed: int = 0


class LocalSignalRTransport:
    def __init__(self, config: StageConfig, *, http_factory=httpx.AsyncClient,
                 socket_factory=NoRedirectConnect):
        config.require()
        if config.mode != SourceMode.PROVIDER or config.manifest.session.source != SIGNALR_SOURCE:
            raise ValueError("Private SignalR provider configuration required")
        self.config = config
        self.http_factory = http_factory
        self.socket_factory = socket_factory
        self.metrics = SignalRLiveMetrics()

    def diagnostics(self):
        return asdict(self.metrics)

    def _envelope(self, topic, payload, receipt):
        if not isinstance(topic, str) or topic not in TOPICS:
            self.metrics.ignored += 1
            return None
        # Pass invalid payloads to the existing decoder as a bounded rejection.
        if not isinstance(payload, str) or len(payload) > MAX_BASE64_CHARS:
            self.metrics.malformed += 1
            payload = ""
        self.metrics.envelopes += 1
        return SignalREnvelope(topic, payload, receipt)

    async def envelopes(self):
        self.config.require()
        self.metrics.attempts += 1
        try:
            async with asyncio.timeout(20):
                url, headers = await _negotiate(self.config, http_factory=self.http_factory)
            # Only credential/affinity headers, not HTTP-specific headers.
            headers = {k: v for k, v in headers.items() if k.lower() in ("authorization", "cookie")}
            async with self.socket_factory(url, additional_headers=headers, proxy=None,
                    open_timeout=10, close_timeout=2, max_size=MAX_WIRE_BYTES,
                    max_queue=4, compression=None, logger=_socket_logger) as socket:
                records = _Records(socket)
                async with asyncio.timeout(10):
                    await _send(socket, {"protocol": "json", "version": 1})
                    handshake, _ = await records.next()
                    if handshake != {}:
                        raise TransportRejected("SignalR handshake rejected")
                    self.metrics.handshakes += 1
                    await _send(socket, {"type": 1, "invocationId": SUBSCRIBE_ID,
                                         "target": "Subscribe", "arguments": [sorted(TOPICS)]})
                subscribed = False
                subscribe_deadline = monotonic() + 10
                next_ping = monotonic() + 10
                early = []
                early_bytes = 0
                while True:
                    now = monotonic()
                    if not subscribed and now >= subscribe_deadline:
                        raise TransportRejected("SignalR subscription acknowledgement missing")
                    if now >= next_ping:
                        await _send(socket, {"type": 6})
                        next_ping = monotonic() + 10
                    deadline = next_ping if subscribed else min(next_ping, subscribe_deadline)
                    try:
                        async with asyncio.timeout(max(0, deadline - monotonic())):
                            message, receipt = await records.next()
                    except TimeoutError:
                        continue
                    kind = message.get("type")
                    if kind == 6:
                        # Hub-level keepalive, in addition to websocket ping/pong.
                        await _send(socket, {"type": 6})
                    elif kind == 7:
                        if message.get("error") and not message.get("allowReconnect"):
                            raise TransportRejected("SignalR hub closed with error")
                        raise TransportInterrupted("SignalR hub closed")
                    elif kind == 3 and message.get("invocationId") == SUBSCRIBE_ID:
                        if subscribed or "error" in message:
                            raise TransportRejected("SignalR subscription rejected")
                        result = message.get("result", {})
                        if result is not None and not isinstance(result, dict):
                            raise TransportRejected("Unexpected SignalR subscription response")
                        subscribed = True
                        self.metrics.subscriptions += 1
                        # Subscribe completion may contain a compressed initial snapshot.
                        # Initial state is the server snapshot; then drain any
                        # bounded updates that raced the acknowledgement.
                        for topic, payload in (result or {}).items():
                            envelope = self._envelope(topic, payload, receipt)
                            if envelope is not None:
                                yield envelope
                        for envelope in early:
                            yield envelope
                        early.clear()
                    elif kind == 1 and isinstance(message.get("target"), str) and message["target"].lower() == "feed":
                        args = message.get("arguments")
                        if not isinstance(args, list) or len(args) != 3 or not isinstance(args[0], str):
                            self.metrics.malformed += 1
                            continue
                        # Third argument is a provider delivery timestamp, not our
                        # receipt time or the inner measurement time.
                        envelope = self._envelope(args[0], args[1], receipt)
                        if envelope is not None:
                            if subscribed:
                                yield envelope
                            else:
                                early_bytes += len(envelope.compressed_payload)
                                if len(early) >= 16 or early_bytes > MAX_WIRE_BYTES:
                                    raise TransportInterrupted("SignalR pre-subscription buffer overflow")
                                early.append(envelope)
                    else:
                        self.metrics.ignored += 1
        except InvalidStatus as exc:
            _status(exc.response.status_code)
            raise TransportRejected("SignalR WebSocket rejected") from None
        except InvalidHandshake:
            raise TransportRejected("SignalR WebSocket handshake rejected") from None
        except ConnectionClosed as exc:
            if exc.rcvd is not None and exc.rcvd.code in (1002, 1003, 1007, 1008, 1009):
                raise TransportRejected("SignalR WebSocket protocol or policy rejected") from None
            raise TransportInterrupted("SignalR transport interrupted") from None
        except (OSError, TimeoutError):
            raise TransportInterrupted("SignalR transport interrupted") from None
