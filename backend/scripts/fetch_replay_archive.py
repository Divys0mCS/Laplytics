"""Collect a small completed-session OpenF1 archive for approved private educational use."""
import argparse
from datetime import datetime, timezone
import os
from pathlib import Path

from urllib.error import URLError

from app.live.access import LiveAccessPolicy, SourceMode
from app.live.discovery import _date
from app.live.staging.archive_fetch import HistoricalClient, collect, save_archive, private_path


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--session-key", type=int, required=True)
    parser.add_argument("--driver", type=int, action="append", required=True)
    parser.add_argument("--start", required=True, help="Explicit timezone-aware historical timestamp")
    parser.add_argument("--seconds", type=int, default=60)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--position", action="store_true")
    parser.add_argument("--confirm-private-authorization", action="store_true")
    parser.add_argument("--confirm-local-retention", action="store_true")
    args = parser.parse_args(argv)
    if not args.confirm_private_authorization or not args.confirm_local_retention:
        parser.error("Confirm permitted private historical access and local retention")
    policy = LiveAccessPolicy(provider_approved=True, persistence_approved=True,
                              approval_reference=os.environ.get("LAPLYTICS_REPLAY_APPROVAL_REFERENCE", ""))
    try:
        policy.require(SourceMode.REPLAY, persist=True)
        output = private_path(args.output)
        now = datetime.now(timezone.utc)
        client = HistoricalClient()
        config, data = collect(client, session_key=args.session_key, drivers=args.driver,
                               start=_date(args.start), seconds=args.seconds, policy=policy,
                               include_position=args.position, now=now)
        count = save_archive(config, data, output, now=now)
    except (URLError, OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError):
        parser.exit(2, "Historical archive collection rejected or unavailable. Check authorization, window, provider and output; no automatic retry.\n")
    print(f"Private historical archive ready: {count} observations; {client.requests} requests. NOT LIVE.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
