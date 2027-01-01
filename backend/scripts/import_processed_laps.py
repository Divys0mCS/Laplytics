"""Validate or privately import explicitly selected processed lap JSON files."""
import argparse
import json
from pathlib import Path

from app.historical.processed_laps import read_processed_laps, ProcessedLapError


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--session", required=True, type=Path, help="Authorized local source session directory")
    parser.add_argument("--lap", required=True, action="append", help="DRIVER:lap_number; repeat to select more")
    parser.add_argument("--confirm-private-authorization", action="store_true")
    parser.add_argument("--apply", action="store_true", help="Save to the opt-in local private database")
    args = parser.parse_args(argv)
    try:
        if args.apply:
            from app.config.settings import settings
            from sqlalchemy.engine import make_url
            if (settings.environment != "development" or not settings.enable_private_weekend_history
                    or make_url(settings.database_url).host not in {"localhost","127.0.0.1","::1","postgres"}):
                raise ProcessedLapError("Import requires opt-in private local development database")
        items = read_processed_laps(args.session, args.lap,
                                    confirm_private_authorization=args.confirm_private_authorization)
        results = [item.summary | {"status":"validated"} for item in items]
        if args.apply:
            from app.database.connection import SessionLocal
            from app.historical.processed_lap_store import save_laps
            from sqlalchemy.exc import SQLAlchemyError
            try:
                with SessionLocal.begin() as db:
                    results = save_laps(db, items)
            except SQLAlchemyError as exc:
                raise ProcessedLapError("Database transaction failed; no data committed") from exc
    except (ValueError, OSError, KeyError, TypeError, OverflowError, RecursionError, AttributeError):
        # Never print source contents, full paths, approval references or DB URLs.
        parser.exit(2, "Processed lap import rejected: check authorization, source schema, selection, bounds or database conflicts.\n")
    print(json.dumps({"applied":args.apply,"lap_count":len(items),"laps":results,
                      "raw_telemetry_available":False},allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
