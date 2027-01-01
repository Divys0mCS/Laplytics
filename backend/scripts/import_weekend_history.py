"""Validate or privately import paired processed lap/weather session CSV files."""
import argparse
import csv
import json
from pathlib import Path

from app.historical.weekend_csv import SESSION_NAMES, WeekendError, parse_session


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", required=True, type=Path)
    parser.add_argument("--season", type=int, required=True)
    parser.add_argument("--event", required=True)
    parser.add_argument("--session", choices=SESSION_NAMES, action="append", required=True)
    parser.add_argument("--confirm-private-authorization", action="store_true")
    parser.add_argument("--apply", action="store_true",
                        help="Commit to the configured private development database; default is validation only")
    args = parser.parse_args(argv)
    if not args.confirm_private_authorization or len(args.session) != len(set(args.session)):
        parser.error("Explicit private data-use authorization and distinct sessions required")
    try:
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
                      "sessions": results}, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
