"""Seed one race of historic lap data from a CSV file into the database.

The CSV is the only data source. Nothing is invented: if the file is missing,
has no rows for the requested season/round, or a row is unusable, the script
reports it and exits (or skips that row) instead of filling in made-up values.

Expected CSV columns (header names must match exactly):

    required: season, round_number, race_name, race_date (YYYY-MM-DD),
              track_name, track_country, track_length_km, track_corners,
              session_type, team_name, driver_name, lap_number,
              lap_time_seconds
    optional: team_base_country, driver_nationality,
              sector_1_time_seconds, sector_2_time_seconds,
              sector_3_time_seconds

Run from the backend folder:

    $env:PYTHONPATH = "."
    python -m scripts.seed_historic_data --season 2024 --round 1 --dry-run
    python -m scripts.seed_historic_data --season 2024 --round 1 --sessions RACE --yes

--dry-run connects, performs the whole seed inside a transaction and rolls it
back, so you see exact counts and nothing is saved. Without --dry-run the
script refuses to write unless you pass --yes.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import math
import sys
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.database.models import (
    DriverModel,
    LapModel,
    RaceModel,
    SessionModel,
    TeamModel,
    TrackModel,
)

SESSION_TYPES = (
    "FP1",
    "FP2",
    "FP3",
    "SPRINT_QUALIFYING",
    "SPRINT",
    "QUALIFYING",
    "RACE",
)

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}

DEFAULT_CSV_PATH = (
    Path(__file__).resolve().parent.parent / "data" / "sample" / "sample_laps.csv"
)

REQUIRED_COLUMNS = (
    "season",
    "round_number",
    "race_name",
    "race_date",
    "track_name",
    "track_country",
    "track_length_km",
    "track_corners",
    "session_type",
    "team_name",
    "driver_name",
    "lap_number",
    "lap_time_seconds",
)

TABLE_ORDER = ("tracks", "races", "sessions", "teams", "drivers", "laps")

NOT_REQUESTED = "session type not requested"
BAD_DRIVER_OR_TEAM = "missing driver or team name"
BAD_LAP_NUMBER = "invalid lap number"
BAD_LAP_TIME = "missing or invalid lap time"
DUPLICATE_ROW = "duplicate row in CSV"


class SeedError(Exception):
    """A problem the user can fix (bad input, unsafe target, missing data)."""


@dataclass
class LapRow:
    session_type: str
    driver_name: str
    team_name: str
    lap_number: int
    lap_time: float
    sector_1: float | None
    sector_2: float | None
    sector_3: float | None


@dataclass
class RacePlan:
    season: int
    round_number: int
    race_name: str
    race_date: str
    track_name: str
    track_country: str
    track_length_km: float
    track_corners: int
    laps: list[LapRow]
    drivers: dict[str, str]  # driver name -> nationality
    teams: dict[str, str]  # team name -> base country
    skipped: Counter = field(default_factory=Counter)
    missing_session_types: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


# --------------------------------------------------------------------------
# Parsing and validation (no database access)
# --------------------------------------------------------------------------


def _clean(value: object) -> str:
    return str(value if value is not None else "").strip()


def _to_int(value: object) -> int | None:
    text_value = _clean(value)
    try:
        return int(text_value)
    except ValueError:
        pass
    try:
        number = float(text_value)
    except ValueError:
        return None
    if math.isfinite(number) and number.is_integer():
        return int(number)
    return None


def _to_float(value: object) -> float | None:
    try:
        number = float(_clean(value))
    except ValueError:
        return None
    return number if math.isfinite(number) else None


def _positive_or_none(value: object) -> float | None:
    number = _to_float(value)
    if number is None or number <= 0:
        return None
    return number


def load_plan(
    csv_path: Path | str,
    season: int,
    round_number: int,
    requested_sessions: Sequence[str],
) -> RacePlan:
    """Read the CSV and build a validated plan. Raises SeedError on any problem."""
    csv_path = Path(csv_path)
    if not csv_path.exists():
        raise SeedError(f"CSV data file not found: {csv_path}")

    with csv_path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        header = reader.fieldnames or []
        missing_columns = [c for c in REQUIRED_COLUMNS if c not in header]
        if missing_columns:
            raise SeedError(
                "CSV is missing required column(s): " + ", ".join(missing_columns)
            )
        rows = [
            row
            for row in reader
            if _to_int(row.get("season")) == season
            and _to_int(row.get("round_number")) == round_number
        ]

    if not rows:
        raise SeedError(
            f"No rows for season {season}, round {round_number} in {csv_path}"
        )

    race_details = {
        (
            _clean(r["race_name"]),
            _clean(r["race_date"]),
            _clean(r["track_name"]),
            _clean(r["track_country"]),
            _to_float(r["track_length_km"]),
            _to_int(r["track_corners"]),
        )
        for r in rows
    }
    if len(race_details) != 1:
        raise SeedError(
            f"Rows for season {season}, round {round_number} describe more than "
            "one race or track (names, date, country, length or corners differ). "
            "Fix the CSV."
        )
    (
        race_name,
        race_date,
        track_name,
        track_country,
        track_length_km,
        track_corners,
    ) = next(iter(race_details))
    if (
        not race_name
        or not track_name
        or not track_country
        or track_length_km is None
        or track_corners is None
    ):
        raise SeedError(
            "Race or track details are incomplete in the CSV (race_name, "
            "track_name, track_country, track_length_km, track_corners)."
        )
    try:
        dt.date.fromisoformat(race_date)
    except ValueError:
        raise SeedError(f"race_date must be YYYY-MM-DD, got {race_date!r}") from None

    requested = [s.strip().upper() for s in requested_sessions]
    skipped: Counter = Counter()
    seen: set[tuple[str, str, int]] = set()
    laps: list[LapRow] = []
    nationalities: dict[str, str] = {}
    base_countries: dict[str, str] = {}

    for row in rows:
        session_type = _clean(row["session_type"]).upper()
        if session_type not in requested:
            skipped[NOT_REQUESTED] += 1
            continue

        driver_name = _clean(row["driver_name"])
        team_name = _clean(row["team_name"])
        if not driver_name or not team_name:
            skipped[BAD_DRIVER_OR_TEAM] += 1
            continue

        lap_number = _to_int(row["lap_number"])
        if lap_number is None or lap_number < 1:
            skipped[BAD_LAP_NUMBER] += 1
            continue

        lap_time = _to_float(row["lap_time_seconds"])
        if lap_time is None or lap_time <= 0:
            skipped[BAD_LAP_TIME] += 1
            continue

        key = (session_type, driver_name, lap_number)
        if key in seen:
            skipped[DUPLICATE_ROW] += 1
            continue
        seen.add(key)

        nationality = _clean(row.get("driver_nationality"))
        if nationality or driver_name not in nationalities:
            nationalities[driver_name] = nationality or nationalities.get(
                driver_name, ""
            )
        base_country = _clean(row.get("team_base_country"))
        if base_country or team_name not in base_countries:
            base_countries[team_name] = base_country or base_countries.get(
                team_name, ""
            )

        laps.append(
            LapRow(
                session_type=session_type,
                driver_name=driver_name,
                team_name=team_name,
                lap_number=lap_number,
                lap_time=lap_time,
                sector_1=_positive_or_none(row.get("sector_1_time_seconds")),
                sector_2=_positive_or_none(row.get("sector_2_time_seconds")),
                sector_3=_positive_or_none(row.get("sector_3_time_seconds")),
            )
        )

    if not laps:
        raise SeedError(
            "No usable lap rows for the requested session type(s). "
            f"Skipped: {dict(skipped)}"
        )

    warnings: list[str] = []
    unknown_nationality = sorted(n for n, v in nationalities.items() if not v)
    if unknown_nationality:
        warnings.append(
            f"{len(unknown_nationality)} driver(s) have no nationality in the CSV "
            "and will be stored as 'Unknown'."
        )
    unknown_country = sorted(n for n, v in base_countries.items() if not v)
    if unknown_country:
        warnings.append(
            f"{len(unknown_country)} team(s) have no base country in the CSV "
            "and will be stored as 'Unknown'."
        )

    found_types = {lap.session_type for lap in laps}
    return RacePlan(
        season=season,
        round_number=round_number,
        race_name=race_name,
        race_date=race_date,
        track_name=track_name,
        track_country=track_country,
        track_length_km=track_length_km,
        track_corners=track_corners,
        laps=laps,
        drivers={n: v or "Unknown" for n, v in nationalities.items()},
        teams={n: v or "Unknown" for n, v in base_countries.items()},
        skipped=skipped,
        missing_session_types=[s for s in requested if s not in found_types],
        warnings=warnings,
    )


# --------------------------------------------------------------------------
# Database work
# --------------------------------------------------------------------------


def _coerce_race_date(value: str) -> object:
    """Return the date in the type the Race.race_date column expects."""
    try:
        python_type = RaceModel.race_date.type.python_type
    except (AttributeError, NotImplementedError):
        return value
    if python_type is dt.datetime:
        return dt.datetime.fromisoformat(value)
    if python_type is dt.date:
        return dt.date.fromisoformat(value)
    return value


def _get_or_create(
    session: Session,
    model: type,
    criteria: tuple,
    factory: Callable[[], object],
    label: str,
    inserted: Counter,
    existing: Counter,
):
    obj = session.scalars(select(model).where(*criteria)).first()
    if obj is None:
        obj = factory()
        session.add(obj)
        session.flush()
        inserted[label] += 1
    else:
        existing[label] += 1
    return obj


def seed(session: Session, plan: RacePlan) -> tuple[Counter, Counter]:
    """Insert whatever is missing. Returns (inserted, already_existing) counts.

    Does not commit. The caller decides between commit and rollback.
    """
    inserted: Counter = Counter()
    existing: Counter = Counter()

    track = _get_or_create(
        session,
        TrackModel,
        (TrackModel.name == plan.track_name,),
        lambda: TrackModel(
            name=plan.track_name,
            country=plan.track_country,
            length_km=plan.track_length_km,
            number_of_corners=plan.track_corners,
        ),
        "tracks",
        inserted,
        existing,
    )

    race = _get_or_create(
        session,
        RaceModel,
        (
            RaceModel.season == plan.season,
            RaceModel.round_number == plan.round_number,
        ),
        lambda: RaceModel(
            name=plan.race_name,
            season=plan.season,
            round_number=plan.round_number,
            track_id=track.track_id,
            race_date=_coerce_race_date(plan.race_date),
        ),
        "races",
        inserted,
        existing,
    )

    session_types = [t for t in SESSION_TYPES if any(lap.session_type == t for lap in plan.laps)]
    sessions: dict[str, SessionModel] = {}
    for session_type in session_types:
        sessions[session_type] = _get_or_create(
            session,
            SessionModel,
            (
                SessionModel.race_id == race.race_id,
                SessionModel.session_type == session_type,
            ),
            lambda st=session_type: SessionModel(
                session_type=st, race_id=race.race_id
            ),
            "sessions",
            inserted,
            existing,
        )

    teams: dict[str, TeamModel] = {}
    for name, base_country in plan.teams.items():
        teams[name] = _get_or_create(
            session,
            TeamModel,
            (TeamModel.name == name,),
            lambda n=name, c=base_country: TeamModel(name=n, base_country=c),
            "teams",
            inserted,
            existing,
        )

    drivers: dict[str, DriverModel] = {}
    for name, nationality in plan.drivers.items():
        drivers[name] = _get_or_create(
            session,
            DriverModel,
            (DriverModel.name == name,),
            lambda n=name, c=nationality: DriverModel(name=n, nationality=c),
            "drivers",
            inserted,
            existing,
        )

    taken: dict[int, set[tuple[int, int]]] = {}
    for session_model in sessions.values():
        rows = session.execute(
            select(LapModel.driver_id, LapModel.lap_number).where(
                LapModel.session_id == session_model.session_id
            )
        ).all()
        taken[session_model.session_id] = {(d, n) for d, n in rows}

    for lap in plan.laps:
        session_model = sessions[lap.session_type]
        driver = drivers[lap.driver_name]
        team = teams[lap.team_name]
        key = (driver.driver_id, lap.lap_number)
        if key in taken[session_model.session_id]:
            existing["laps"] += 1
            continue
        taken[session_model.session_id].add(key)
        session.add(
            LapModel(
                session_id=session_model.session_id,
                driver_id=driver.driver_id,
                team_id=team.team_id,
                lap_number=lap.lap_number,
                lap_time_seconds=lap.lap_time,
                sector_1_time_seconds=lap.sector_1,
                sector_2_time_seconds=lap.sector_2,
                sector_3_time_seconds=lap.sector_3,
            )
        )
        inserted["laps"] += 1
    session.flush()

    return inserted, existing


def _database_size_bytes(session: Session) -> int | None:
    """Real database size on PostgreSQL; None on other databases."""
    if session.get_bind().dialect.name != "postgresql":
        return None
    return session.execute(text("SELECT pg_database_size(current_database())")).scalar_one()


def _format_bytes(size: int) -> str:
    if abs(size) >= 1024 * 1024:
        return f"{size / (1024 * 1024):.2f} MB"
    return f"{size / 1024:.1f} KB"


# --------------------------------------------------------------------------
# Target safety and command line
# --------------------------------------------------------------------------


def describe_target(url: str) -> tuple[str, str]:
    """Return (host[:port], database name) without any credentials."""
    parsed = make_url(url)
    host = parsed.host or "(no host)"
    if parsed.port:
        host = f"{host}:{parsed.port}"
    return host, parsed.database or "(no database)"


def is_local(url: str) -> bool:
    host = make_url(url).host
    return host is None or host in LOCAL_HOSTS


def get_database_url() -> str:
    from app.config.settings import settings

    return settings.database_url


def get_session_factory() -> Callable[[], Session]:
    from app.database.connection import SessionLocal

    return SessionLocal


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Seed one race of historic lap data from a CSV file.",
    )
    parser.add_argument("--season", type=int, required=True, help="Season year, e.g. 2024")
    parser.add_argument("--round", type=int, required=True, help="Round number in that season")
    parser.add_argument(
        "--sessions",
        nargs="+",
        default=["RACE"],
        choices=SESSION_TYPES,
        help="Session type(s) to seed (default: RACE)",
    )
    parser.add_argument(
        "--csv",
        type=Path,
        default=DEFAULT_CSV_PATH,
        help=f"CSV data file (default: {DEFAULT_CSV_PATH})",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run everything in a transaction, report exact counts, then roll back",
    )
    parser.add_argument(
        "--yes",
        action="store_true",
        help="Confirm that you want to write to the database",
    )
    parser.add_argument(
        "--allow-local",
        action="store_true",
        help="Allow a localhost database (refused by default)",
    )
    return parser.parse_args(argv)


def print_plan(
    plan: RacePlan, host: str, db_name: str, csv_path: Path, dry_run: bool
) -> None:
    mode = "DRY RUN (nothing will be saved)" if dry_run else "WRITE"
    print(f"Mode:      {mode}")
    print(f"Database:  {db_name} on {host}")
    print(f"CSV:       {csv_path}")
    print(
        f"Race:      {plan.race_name} - season {plan.season}, "
        f"round {plan.round_number}, {plan.race_date}"
    )
    print(
        f"Track:     {plan.track_name} ({plan.track_country}), "
        f"{plan.track_length_km} km, {plan.track_corners} corners"
    )
    per_session = Counter(lap.session_type for lap in plan.laps)
    for session_type in SESSION_TYPES:
        if session_type in per_session:
            print(f"  {session_type}: {per_session[session_type]} lap(s)")
    print(f"  teams: {len(plan.teams)}, drivers: {len(plan.drivers)}")
    for session_type in plan.missing_session_types:
        print(f"Warning: no usable rows for requested session {session_type}; skipping it.")
    for reason, count in plan.skipped.items():
        print(f"Skipped {count} row(s): {reason}")
    for warning in plan.warnings:
        print(f"Warning: {warning}")
    print("Check the race, date and lap times above against the official results.")
    print()


def print_result(inserted: Counter, existing: Counter, dry_run: bool) -> None:
    heading = "Would insert (rolled back)" if dry_run else "Inserted"
    print(f"{heading}:")
    for table in TABLE_ORDER:
        print(f"  {table:9s} {inserted[table]:5d} new, {existing[table]:5d} already present")
    print(f"Total new rows: {sum(inserted.values())}")


def _run(args: argparse.Namespace) -> int:
    plan = load_plan(args.csv, args.season, args.round, args.sessions)

    database_url = get_database_url()
    host, db_name = describe_target(database_url)
    if is_local(database_url) and not args.allow_local:
        raise SeedError(
            f"The configured database is local ({host}). Refusing to seed. "
            "Use --allow-local to override."
        )

    print_plan(plan, host, db_name, args.csv, args.dry_run)

    if not args.dry_run and not args.yes:
        raise SeedError(
            "Refusing to write without --yes. Use --dry-run to preview, "
            "or add --yes to confirm."
        )

    session = get_session_factory()()
    try:
        size_before = _database_size_bytes(session)
        inserted, existing = seed(session, plan)
        if args.dry_run:
            session.rollback()
            size_after = None
        else:
            session.commit()
            size_after = _database_size_bytes(session)
        print_result(inserted, existing, args.dry_run)
        if size_before is not None and size_after is not None:
            print(
                f"Database size: {_format_bytes(size_before)} -> "
                f"{_format_bytes(size_after)} "
                f"({_format_bytes(size_after - size_before)} added). "
                "Neon's free tier allows about 512 MB."
            )
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        return _run(args)
    except SeedError as exc:
        print(f"Error: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())