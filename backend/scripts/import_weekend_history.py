"""Validate or privately import paired processed lap/weather session CSV files."""
import argparse
import csv
import json
from pathlib import Path

from app.historical.weekend_csv import SESSION_NAMES, WeekendError, parse_session
from app.historical.weekend_discovery import aggregate, discover


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", required=True, type=Path)
    parser.add_argument("--season", type=int)
    parser.add_argument("--discover", action="store_true", help="Find complete pairs by filename, optionally filter season/event")
    parser.add_argument("--event")
    parser.add_argument("--session", choices=SESSION_NAMES, action="append")
    parser.add_argument("--confirm-private-authorization", action="store_true")
    parser.add_argument("--apply", action="store_true",
                        help="Commit to the configured private development database; default is validation only")
    args = parser.parse_args(argv)
    if not args.confirm_private_authorization:
        parser.error("Explicit private data-use authorization required")
    if args.discover and args.session:
        parser.error("Discovery cannot be combined with explicit sessions")
    if not args.discover and (args.season is None or not args.event or not args.session
                              or len(args.session) != len(set(args.session))):
        parser.error("Specify season, event and distinct sessions, or use --discover")
    discovery = None
    try:
        if args.discover:
            discovery = discover(args.directory, season=args.season, event=args.event)
            if discovery.incomplete or not discovery.complete:
                print(json.dumps({"classification": "private_processed_weekend_import",
                                  "applied": False, "discovery": discovery.report(),
                                  "sessions": []}, allow_nan=False))
                return 3
            sessions = discovery.parse_all()
        else:
            sessions = [parse_session(args.directory, args.season, args.event, name) for name in args.session]
        results = [s.summary() | {"status": "validated"} for s in sessions]
        if args.apply:
            from app.config.settings import settings
            from app.database.connection import SessionLocal
            from app.historical.weekend_store import save_sessions
            from sqlalchemy.engine import make_url
            from sqlalchemy.exc import SQLAlchemyError
            if settings.environment != "development" or not settings.enable_private_weekend_history:
                raise WeekendError("Import requires development mode and private history opt-in")
            if make_url(settings.database_url).host not in {"localhost", "127.0.0.1", "::1", "postgres"}:
                raise WeekendError("Import must target a local private database")
            try:
                with SessionLocal.begin() as db:
                    results = save_sessions(db, sessions)
            except SQLAlchemyError as exc:
                raise WeekendError("Transaction failed; no data committed") from exc
    except (OSError, UnicodeError, csv.Error, WeekendError) as exc:
        # Avoid logging absolute private paths or data values.
        reason = str(exc) if isinstance(exc, WeekendError) else "Could not read the paired CSV files"
        parser.exit(2, f"Import rejected: {reason}\n")
    print(json.dumps({"classification": "private_processed_weekend_import", "applied": args.apply,
                      "sessions": results, "coverage": aggregate(sessions),
                      "discovery": discovery.report() if discovery else None}, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
