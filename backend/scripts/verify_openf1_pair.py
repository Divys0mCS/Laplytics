"""Download and store two OpenF1 laps in an explicitly selected local Docker database."""

import argparse
from types import SimpleNamespace

import httpx
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError

from app.config.settings import settings
from app.database.connection import SessionLocal
from app.database.models import LapModel
from app.database.urls import resolve_database_url
from scripts.export_openf1_lap import export_lap
from scripts.import_canonical_trace import store_export


def verify_pair(db, client, laps, session_key, driver_number, download=export_lap, store=store_export):
    first, second = laps
    if first is None or second is None:
        raise ValueError("Both RacePulse lap IDs must already exist")
    if first.lap_id == second.lap_id or (first.session_id, first.driver_id) != (
        second.session_id, second.driver_id
    ):
        raise ValueError("Select two distinct laps from the same RacePulse driver and session")
    payloads = [
        download(client, SimpleNamespace(
            session_key=session_key, driver_number=driver_number,
            lap_number=lap.lap_number, session_id=lap.session_id,
            driver_id=lap.driver_id, lap_id=lap.lap_id,
        ))
        for lap in laps
    ]
    return [store(db, payload) for payload in payloads]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--session-key", required=True, type=int)
    parser.add_argument("--driver-number", required=True, type=int)
    parser.add_argument("--lap-ids", required=True, nargs=2, type=int)
    parser.add_argument("--confirm-mapping", required=True, action="store_true",
                        help="Confirm the local laps match the provider event and driver")
    args = parser.parse_args()
    if min(args.session_key, args.driver_number, *args.lap_ids) <= 0:
        parser.error("Keys and IDs must be positive")
    url = make_url(resolve_database_url())
    if settings.environment != "development" or url.host != "postgres":
        parser.error("Run this command inside the local RacePulse Compose backend")
    try:
        with httpx.Client(timeout=20) as client, SessionLocal.begin() as db:
            laps = [db.get(LapModel, lap_id) for lap_id in args.lap_ids]
            counts = verify_pair(db, client, laps, args.session_key, args.driver_number)
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
        parser.exit(1, f"Verification failed. No traces committed. {exc}\n")
    except SQLAlchemyError:
        parser.exit(1, "Database operation failed. Check local PostgreSQL and migration status.\n")
    for lap_id, count in zip(args.lap_ids, counts):
        print(f"Lap {lap_id}: saved {count} speed observations")


if __name__ == "__main__":
    main()
