"""Canonical corpus binding for in-process historical evaluation.

This digest detects a changed corpus; it is not a signature, rights check or
proof of data origin. No raw private metadata is exported.
"""
from datetime import timezone
from hashlib import sha256
import json

from app.prediction.historical.dataset import Dataset


def _utc(value):
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds")


def corpus_fingerprint(data: Dataset) -> str:
    """Hash normalized record content independent of JSON formatting/order."""
    digest = sha256()
    def feed(record):
        digest.update(json.dumps(record, ensure_ascii=True, separators=(",", ":"), allow_nan=False).encode("utf-8"))
        digest.update(b"\n")

    feed(("laplytics-historical-corpus-v1", data.version, data.classification,
          data.source, data.authorization_reference))
    for s in sorted(data.sessions, key=lambda item: item.session_key):
        feed(("session", s.session_key, s.meeting_key, s.kind, _utc(s.starts_at), _utc(s.ends_at),
              sorted(s.drivers)))
    for r in sorted(data.laps, key=lambda item: (item.session_key, item.driver_number, item.lap_number)):
        feed(("lap", r.session_key, r.driver_number, r.lap_number, _utc(r.completed_at),
              _utc(r.available_at), r.duration_ms, r.quality))
    return digest.hexdigest()


def require_same_corpus(data: Dataset, classification: str, fingerprint: str):
    if data.classification != classification or corpus_fingerprint(data) != fingerprint:
        raise ValueError("Evaluation result is bound to a different corpus")
