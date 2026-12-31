"""Prepare an active-session manifest from authorized local metadata snapshots."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path

from app.live.discovery import discover_session
from app.live.staging.config import OPENF1_SOURCE, MAX_MANIFEST_BYTES
from app.live.staging.normalize import reject_constant, unique_fields

MAX_METADATA_BYTES = 2 * 1024 * 1024
MAX_ROWS = 10000
REPO = Path(__file__).resolve().parents[2]
PRIVATE = REPO / "backend" / "data" / "private"


def read_metadata(path):
    with path.open("rb") as source:
        raw = source.read(MAX_METADATA_BYTES + 1)
    if len(raw) > MAX_METADATA_BYTES:
        raise ValueError("Metadata file exceeds limit")
    rows = json.loads(raw, object_pairs_hook=unique_fields, parse_constant=reject_constant)
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_ROWS or any(not isinstance(row, dict) for row in rows):
        raise ValueError("Expected bounded JSON object list")
    return rows


def prepare(sessions, drivers, key, *, now=None):
    if type(key) is not int or key <= 0:
        raise ValueError("Explicit active session key required")
    manifest = discover_session(OPENF1_SOURCE, sessions, drivers, session_key=key)
    now = now or datetime.now(timezone.utc)
    if now.utcoffset() is None or not manifest.session.starts_at <= now < manifest.session.ends_at:
        raise ValueError("Selected session is not currently active")
    return manifest


def write_private(manifest, output):
    path = output.resolve()
    if path.is_relative_to(REPO) and not path.is_relative_to(PRIVATE):
        raise ValueError("Place manifest in ignored backend/data/private or outside the repository")
    data = manifest.model_dump_json(indent=2).encode("utf-8")
    if len(data) > MAX_MANIFEST_BYTES:
        raise ValueError("Manifest exceeds stage limit")
    path.parent.mkdir(parents=True, exist_ok=True)
    # Do not replace an existing private manifest. Restrictive mode on POSIX;
    # Windows file ACLs remain an operator responsibility.
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as sink:
        sink.write(data)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sessions", type=Path, required=True)
    parser.add_argument("--drivers", type=Path, required=True)
    parser.add_argument("--session-key", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--confirm-local-metadata-retention", action="store_true")
    args = parser.parse_args(argv)
    if not args.confirm_local_metadata_retention:
        parser.error("Confirm authorized local metadata processing and retention")
    try:
        manifest = prepare(read_metadata(args.sessions), read_metadata(args.drivers), args.session_key)
        write_private(manifest, args.output)
    except (ValueError, KeyError, TypeError, OSError, RecursionError):
        parser.exit(2, "Manifest preparation rejected. Check local metadata, active session, output and authorization.\n")
    print("Private manifest created. No provider connection attempted.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
