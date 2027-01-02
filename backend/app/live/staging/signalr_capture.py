"""Bounded private JSONL captures, independently readable without networking.

Preserve checked compressed payloads and original receipt timestamps. The
manifest records provider provenance; a capture is never a fictional fixture.
"""
from contextlib import contextmanager
from datetime import datetime
import json
import os
from pathlib import Path
from uuid import uuid4

from app.live.access import SourceMode
from app.live.discovery import SessionManifest
from app.live.signalr_adapter import MAX_BASE64_CHARS, TOPICS, SignalREnvelope, decode_message
from app.live.staging.config import SIGNALR_SOURCE, StageConfig, MAX_MANIFEST_BYTES
from app.live.staging.normalize import unique_fields, reject_constant
from app.live.staging.transport import TransportInterrupted, TransportRejected

FORMAT = "laplytics-signalr-capture-v1"
MAX_CAPTURE_BYTES = 2 * 1024**3
MAX_LINE_BYTES = MAX_BASE64_CHARS + 1024
DEFAULT_CAPTURE_DIR = Path(__file__).resolve().parents[3] / "data" / "private" / "signalr"


class SignalRCapture:
    def __init__(self, config: StageConfig, directory: Path = DEFAULT_CAPTURE_DIR, *,
                 max_bytes=MAX_CAPTURE_BYTES):
        config.require()
        config.policy.require(SourceMode.PROVIDER, persist=True)
        if (config.mode != SourceMode.PROVIDER or config.manifest.session.source != SIGNALR_SOURCE
                or not 0 < max_bytes <= MAX_CAPTURE_BYTES):
            raise ValueError("Invalid private SignalR capture configuration")
        self.config, self.directory, self.max_bytes = config, directory, max_bytes
        self.files = self.recorded = self.bytes_written = 0

    @contextmanager
    def attempt(self):
        """One exclusively created file per connection attempt; never overwrite."""
        self.config.require()
        self.config.policy.require(SourceMode.PROVIDER, persist=True)
        manifest = self.config.manifest
        try:
            self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            path = self.directory / (uuid4().hex + ".signalr.jsonl")
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as file:
                size = 0

                def write(row):
                    nonlocal size
                    data = json.dumps(row, allow_nan=False, separators=(",", ":")).encode() + b"\n"
                    if len(data) > MAX_LINE_BYTES or size + len(data) > self.max_bytes:
                        raise TransportRejected("Private SignalR capture limit reached")
                    file.write(data)
                    file.flush()
                    size += len(data)
                    self.bytes_written += len(data)

                write({"format": FORMAT, "manifest": manifest.model_dump(mode="json")})
                self.files += 1

                def record(envelope):
                    write({"topic": envelope.topic, "compressed_payload": envelope.compressed_payload,
                           "received_at": envelope.received_at.isoformat()})
                    self.recorded += 1

                yield record
        except TransportInterrupted:
            # ConnectionError derives from OSError; preserve retry/gap semantics
            # when a network failure unwinds the capture context.
            raise
        except OSError:
            raise TransportRejected("Private SignalR capture unavailable") from None

    def diagnostics(self):
        return {"files": self.files, "recorded": self.recorded, "bytes_written": self.bytes_written}


def _read_json_line(file, limit):
    line = file.readline(limit + 1)
    if not line:
        return None
    if len(line) > limit or not line.endswith(b"\n"):
        raise ValueError("Oversized or incomplete capture line")
    value = json.loads(line, object_pairs_hook=unique_fields, parse_constant=reject_constant)
    if not isinstance(value, dict):
        raise ValueError("Invalid capture object")
    return value


@contextmanager
def read_signalr_capture(path: Path):
    """Return (manifest, iterator of original envelopes); no network or live flag.

    Caller must be authorized to retain/process the capture. Every envelope is
    revalidated by the same parser against its original manifest and receipt.
    """
    with path.open("rb") as file:
        if os.fstat(file.fileno()).st_size > MAX_CAPTURE_BYTES:
            raise ValueError("Capture exceeds size limit")
        header = _read_json_line(file, MAX_MANIFEST_BYTES + 1024)
        if not header or set(header) != {"format", "manifest"} or header["format"] != FORMAT:
            raise ValueError("Invalid SignalR capture header")
        manifest = SessionManifest.model_validate_json(json.dumps(header["manifest"]), strict=True)
        if manifest.session.source != SIGNALR_SOURCE:
            raise ValueError("Capture requires actual provider provenance")

        def envelopes():
            while (row := _read_json_line(file, MAX_LINE_BYTES)) is not None:
                if (set(row) != {"topic", "compressed_payload", "received_at"}
                    or not isinstance(row["topic"], str) or row["topic"] not in TOPICS
                    or not isinstance(row["compressed_payload"], str)
                    or not isinstance(row["received_at"], str)):
                    raise ValueError("Invalid SignalR capture record")
                envelope = SignalREnvelope(row["topic"], row["compressed_payload"],
                                           datetime.fromisoformat(row["received_at"]))
                decode_message(envelope, manifest)
                yield envelope

        yield manifest, envelopes()
