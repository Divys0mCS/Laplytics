"""Private, revision-bound evidence containers; hashes detect changes, not origin."""
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re

KINDS = frozenset({"provider_sample", "provider_session", "historical_model", "host_observation"})
MAX_BYTES = 2 * 1024 * 1024
HEX40 = re.compile(r"[0-9a-f]{40}")
HEX64 = re.compile(r"[0-9a-f]{64}")


def revision(value):
    if not isinstance(value, str) or not HEX40.fullmatch(value):
        raise ValueError("Expected explicit 40-character Git revision")
    return value


def utc(value):
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError("Expected timezone-aware clock")
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds")


def timestamp(value):
    if not isinstance(value, str) or len(value) > 40:
        raise ValueError("Expected an ISO timestamp")
    result = datetime.fromisoformat(value)
    if result.utcoffset() is None:
        raise ValueError("Expected timezone-aware timestamp")
    return result.astimezone(timezone.utc)


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True, allow_nan=False,
                      separators=(",", ":")).encode("utf-8")


def digest(value):
    return sha256(canonical(value)).hexdigest()


def wrap(kind, release_revision, report, *, now=None):
    if kind not in KINDS or not isinstance(report, dict):
        raise ValueError("Invalid evidence kind or report")
    payload = {"schema_version": 1, "kind": kind, "release_revision": revision(release_revision),
               "created_at": utc(now or datetime.now(timezone.utc)), "report": report}
    envelope = payload | {"sha256": digest(payload)}
    if len(canonical(envelope)) > MAX_BYTES:
        raise ValueError("Evidence envelope too large")
    return envelope


def verify(envelope, kind, release_revision, *, now=None):
    keys = {"schema_version", "kind", "release_revision", "created_at", "report", "sha256"}
    if (not isinstance(envelope, dict) or set(envelope) != keys
        or type(envelope["schema_version"]) is not int or envelope["schema_version"] != 1
        or kind not in KINDS or envelope["kind"] != kind
        or envelope["release_revision"] != revision(release_revision)
        or not isinstance(envelope["report"], dict)
        or not isinstance(envelope["sha256"], str) or not HEX64.fullmatch(envelope["sha256"])):
        raise ValueError("Invalid or mismatched evidence envelope")
    if timestamp(envelope["created_at"]) > (now or datetime.now(timezone.utc)):
        raise ValueError("Evidence timestamp is in the future")
    if digest({k: v for k, v in envelope.items() if k != "sha256"}) != envelope["sha256"]:
        raise ValueError("Evidence content changed")
    return envelope["report"]


def _unique(pairs):
    output = {}
    for key, value in pairs:
        if key in output:
            raise ValueError("Duplicate JSON key")
        output[key] = value
    return output


def _constant(_):
    raise ValueError("Non-finite JSON number")


def parse_json(data):
    return json.loads(data, object_pairs_hook=_unique, parse_constant=_constant)


def read_private_report(path: Path):
    with path.open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if not raw or len(raw) > MAX_BYTES:
        raise ValueError("Evidence file is empty or exceeds the limit")
    return parse_json(raw)
