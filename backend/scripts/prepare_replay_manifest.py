"""Prepare a completed-session manifest from authorized local OpenF1 metadata."""
import argparse
from datetime import datetime, timezone
from pathlib import Path

from app.live.discovery import discover_session
from app.live.staging.config import REPLAY_SOURCE, REPLAY_GRACE
from scripts.prepare_live_manifest import read_metadata, write_private


def prepare(sessions, drivers, key, *, now=None):
    if type(key) is not int or key <= 0:
        raise ValueError("Explicit completed session key required")
    manifest = discover_session(REPLAY_SOURCE, sessions, drivers, session_key=key)
    now = now or datetime.now(timezone.utc)
    if now.utcoffset() is None or now < manifest.session.ends_at + REPLAY_GRACE:
        raise ValueError("Selected session has not cleared the historical availability window")
    return manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sessions", type=Path, required=True)
    parser.add_argument("--drivers", type=Path, required=True)
    parser.add_argument("--session-key", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--confirm-private-authorization", action="store_true")
    args = parser.parse_args(argv)
    if not args.confirm_private_authorization:
        parser.error("Confirm authorized local historical processing and retention")
    try:
        manifest = prepare(read_metadata(args.sessions), read_metadata(args.drivers), args.session_key)
        write_private(manifest, args.output)
    except (ValueError, KeyError, TypeError, OSError, RecursionError, OverflowError):
        parser.exit(2, "Replay manifest rejected. Check local metadata, completed session, output and authorization.\n")
    print("Private historical manifest created. No provider connection attempted.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
