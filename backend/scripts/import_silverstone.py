"""Import the verified 2024 Silverstone qualifying pair into local RacePulse."""

import argparse
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

import httpx
from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError

from app.config.settings import settings
from app.database.connection import SessionLocal
from app.database.models import DriverModel, LapModel, RaceModel, SessionModel
from app.database.urls import resolve_database_url
from scripts.export_openf1_lap import fetch_rows, lap_window, normalize_lap
from scripts.import_canonical_trace import store_export
from scripts.seed_historic_data import load_plan, seed

SESSION_KEY = 9554
DRIVER_NUMBER = 1
LAP_NUMBERS = (20, 23)


def download_pair(client):
    identity = {"session_key": SESSION_KEY, "driver_number": DRIVER_NUMBER}
    pair = []
    for number in LAP_NUMBERS:
        laps = fetch_rows(client, "laps", identity | {"lap_number": number})
        if len(laps) != 1 or laps[0]["lap_number"] != number:
            raise ValueError(f"Expected one OpenF1 record for lap {number}")
        lap, = laps
        start, end = lap_window(lap)
        samples = fetch_rows(client, "car_data", identity | {
            "date>": (start - timedelta(milliseconds=1)).isoformat(),
            "date<": end.isoformat(),
        })
        pair.append((lap, samples))
    return pair


def import_pair(db, pair):
    template = Path(__file__).resolve().parents[1] / "data/sample/sample_laps.csv"
    plan = load_plan(template, 2024, 10, ["RACE"])
    base_lap = next(lap for lap in plan.laps if lap.driver_name == "Max Verstappen")
    plan.laps = [
        replace(base_lap, session_type="QUALIFYING", lap_number=lap["lap_number"],
                lap_time=lap["lap_duration"],
                sector_1=lap.get("duration_sector_1"),
                sector_2=lap.get("duration_sector_2"),
                sector_3=lap.get("duration_sector_3"))
        for lap, _ in pair
    ]
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": SESSION_KEY})
    seed(db, plan)
    statement = (
        select(LapModel)
        .join(SessionModel, LapModel.session_id == SessionModel.session_id)
        .join(RaceModel, SessionModel.race_id == RaceModel.race_id)
        .join(DriverModel, LapModel.driver_id == DriverModel.driver_id)
        .where(RaceModel.season == 2024, RaceModel.round_number == 10,
               SessionModel.session_type == "QUALIFYING",
               DriverModel.name == base_lap.driver_name)
    )
    imported = []
    for lap, samples in pair:
        number = lap["lap_number"]
        local = db.scalars(statement.where(LapModel.lap_number == number)).one()
        if abs(local.lap_time_seconds - lap["lap_duration"]) > 0.001:
            raise ValueError(f"Existing lap {number} has different timing")
        manifest, observations = normalize_lap(
            lap, samples, SESSION_KEY, DRIVER_NUMBER,
            local.session_id, local.driver_id, local.lap_id,
        )
        count = store_export(db, {
            "manifest": manifest,
            "samples": [sample.model_dump() for sample in observations],
        })
        imported.append((number, local.lap_id, count))
    return imported


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", required=True, action="store_true",
                        help="Create matching laps and replace their existing traces")
    parser.parse_args()
    url = make_url(resolve_database_url())
    if settings.environment != "development" or url.host != "postgres" or url.database != "racepulse":
        parser.error("Run inside the local RacePulse Compose backend")
    try:
        with httpx.Client(timeout=20) as client:
            pair = download_pair(client)
        with SessionLocal.begin() as db:
            imported = import_pair(db, pair)
    except (httpx.HTTPError, ValueError, KeyError, TypeError, SQLAlchemyError) as exc:
        parser.exit(1, f"Import failed: {type(exc).__name__}. Check OpenF1 access and local database status.\n")
    for number, lap_id, count in imported:
        print(f"Qualifying lap {number} (local ID {lap_id}): stored {count} speed observations")


if __name__ == "__main__":
    main()
