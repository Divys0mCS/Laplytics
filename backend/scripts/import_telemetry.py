"""Import distance traces for laps already present in RacePulse."""

import argparse
import csv
import sys
from collections import defaultdict
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from app.database.connection import SessionLocal
from app.database.models import DriverModel, LapModel, LapTraceModel, RaceModel, SessionModel
from app.schemas.telemetry import TraceSample

MAX_ROWS = 500_000
MAX_SAMPLES_PER_LAP = 20_000
REQUIRED_COLUMNS = {"driver_name", "lap_number", "distance_m", "speed_kph"}


def load_traces(path):
    traces = defaultdict(list)
    with path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        if not REQUIRED_COLUMNS.issubset(reader.fieldnames or []):
            raise ValueError("Missing required columns: " + ", ".join(sorted(REQUIRED_COLUMNS)))
        for count, row in enumerate(reader, start=1):
            if count > MAX_ROWS:
                raise ValueError("Too many samples in one import")
            try:
                driver = row["driver_name"].strip()
                number = int(row["lap_number"])
                if not driver or number < 1:
                    raise ValueError("Invalid driver or lap number")
                sample = TraceSample.model_validate({
                    key: row[key] for key in TraceSample.model_fields if row.get(key) not in (None, "")
                })
            except (ValueError, AttributeError, TypeError) as exc:
                raise ValueError(f"Invalid telemetry at CSV row {reader.line_num}") from exc
            if sample.distance_m is None:
                raise ValueError(f"Missing distance at CSV row {reader.line_num}")
            trace = traces[driver, number]
            if len(trace) >= MAX_SAMPLES_PER_LAP:
                raise ValueError(f"Too many samples for {driver}, lap {number}")
            if trace and sample.distance_m <= trace[-1]["distance_m"]:
                raise ValueError(f"Distances must increase for {driver}, lap {number}")
            trace.append(sample.model_dump(exclude_none=True))
    if not traces or any(len(trace) < 2 for trace in traces.values()):
        raise ValueError("Each imported lap must contain at least two samples")
    return traces


def store_traces(db, traces, *, season, round_number, session_type, source):
    statement = (
        select(DriverModel.name, LapModel.lap_number, LapModel.lap_id)
        .select_from(LapModel)
        .join(DriverModel, DriverModel.driver_id == LapModel.driver_id)
        .join(SessionModel, SessionModel.session_id == LapModel.session_id)
        .join(RaceModel, RaceModel.race_id == SessionModel.race_id)
        .where(
            RaceModel.season == season,
            RaceModel.round_number == round_number,
            SessionModel.session_type == session_type,
        )
    )
    matches = defaultdict(list)
    for driver, number, lap_id in db.execute(statement):
        matches[driver, number].append(lap_id)
    for key in traces:
        if len(matches[key]) != 1:
            raise ValueError(f"Expected exactly one database lap for {key[0]}, lap {key[1]}")
    for key, samples in traces.items():
        upsert_trace(db, matches[key][0], source, samples)


def upsert_trace(db, lap_id, source, samples):
    insert = sqlite_insert if db.get_bind().dialect.name == "sqlite" else postgres_insert
    table = LapTraceModel.__table__
    statement = insert(table).values(lap_id=lap_id, source=source, samples=samples)
    db.execute(statement.on_conflict_do_update(
        index_elements=[table.c.lap_id],
        set_={"source": statement.excluded.source, "samples": statement.excluded.samples},
    ))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    parser.add_argument("--season", type=int, required=True)
    parser.add_argument("--round", type=int, required=True)
    parser.add_argument("--session", default="RACE", type=str.upper)
    parser.add_argument("--source", required=True, help="Human-readable dataset and provenance label")
    args = parser.parse_args()
    if not args.source.strip() or len(args.source) > 200:
        parser.error("--source must contain 1 to 200 characters")
    try:
        traces = load_traces(args.csv)
        with SessionLocal.begin() as db:
            store_traces(db, traces, season=args.season, round_number=args.round,
                         session_type=args.session, source=args.source.strip())
    except (ValueError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(f"Imported {len(traces)} lap trace(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
