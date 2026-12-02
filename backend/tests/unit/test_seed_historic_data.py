"""Tests for scripts/seed_historic_data.py.

All data here is synthetic and written to a temporary CSV. Database tests use
a throwaway in-memory SQLite database, so they never touch Neon or the local
Postgres. The target-safety tests patch get_database_url / get_session_factory.
"""

import csv

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database.base import Base
from app.database.models import (
    DriverModel,
    LapModel,
    RaceModel,
    SessionModel,
    TeamModel,
    TrackModel,
)
from scripts import seed_historic_data as seed

HEADER = [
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
    "team_base_country",
    "driver_name",
    "driver_nationality",
    "lap_number",
    "lap_time_seconds",
    "sector_1_time_seconds",
    "sector_2_time_seconds",
    "sector_3_time_seconds",
]

REMOTE_URL = "postgresql+pg8000://user:s3cret@ep-example.neon.tech/neondb"


def make_row(**overrides):
    row = {
        "season": "2099",
        "round_number": "7",
        "race_name": "Test Grand Prix",
        "race_date": "2099-06-01",
        "track_name": "Test Circuit",
        "track_country": "Testland",
        "track_length_km": "4.5",
        "track_corners": "12",
        "session_type": "RACE",
        "team_name": "Team Alpha",
        "team_base_country": "Testland",
        "driver_name": "Driver One",
        "driver_nationality": "Testish",
        "lap_number": "1",
        "lap_time_seconds": "80.5",
        "sector_1_time_seconds": "25.0",
        "sector_2_time_seconds": "30.0",
        "sector_3_time_seconds": "25.5",
    }
    row.update({key: str(value) for key, value in overrides.items()})
    return row


def write_csv(path, rows, header=HEADER):
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=header, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    return path


@pytest.fixture()
def csv_path(tmp_path):
    rows = [
        make_row(lap_number=1),
        make_row(lap_number=2, lap_time_seconds="79.9"),
        make_row(
            driver_name="Driver Two",
            team_name="Team Beta",
            driver_nationality="Otherish",
            lap_number=1,
            lap_time_seconds="81.0",
        ),
        make_row(session_type="QUALIFYING", lap_number=1, lap_time_seconds="78.0"),
        # A different race: must be ignored when seeding season 2099 round 7.
        make_row(season=2098, round_number=1, race_name="Other GP", lap_number=1),
    ]
    return write_csv(tmp_path / "laps.csv", rows)


@pytest.fixture()
def seed_engine():
    engine = create_engine(
        "sqlite://",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.fixture()
def seed_session_factory(seed_engine):
    return sessionmaker(bind=seed_engine, autoflush=False)


@pytest.fixture()
def seed_db(seed_session_factory):
    session = seed_session_factory()
    yield session
    session.close()


def count(session, model):
    return session.scalar(select(func.count()).select_from(model))


# --------------------------------------------------------------------------
# load_plan: parsing and validation
# --------------------------------------------------------------------------


def test_load_plan_filters_by_season_and_round(csv_path):
    plan = seed.load_plan(csv_path, 2099, 7, ["RACE", "QUALIFYING"])

    assert plan.race_name == "Test Grand Prix"
    assert plan.track_name == "Test Circuit"
    assert len(plan.laps) == 4
    assert set(plan.teams) == {"Team Alpha", "Team Beta"}
    assert set(plan.drivers) == {"Driver One", "Driver Two"}


def test_load_plan_only_keeps_requested_sessions(csv_path):
    plan = seed.load_plan(csv_path, 2099, 7, ["RACE"])

    assert len(plan.laps) == 3
    assert {lap.session_type for lap in plan.laps} == {"RACE"}
    assert plan.skipped[seed.NOT_REQUESTED] == 1


def test_load_plan_reports_requested_sessions_without_data(csv_path):
    plan = seed.load_plan(csv_path, 2099, 7, ["RACE", "FP1"])

    assert plan.missing_session_types == ["FP1"]


def test_load_plan_missing_file_raises(tmp_path):
    with pytest.raises(seed.SeedError, match="not found"):
        seed.load_plan(tmp_path / "nope.csv", 2099, 7, ["RACE"])


def test_load_plan_no_rows_for_season_and_round(csv_path):
    with pytest.raises(seed.SeedError, match="No rows"):
        seed.load_plan(csv_path, 1900, 1, ["RACE"])


def test_load_plan_missing_required_column(tmp_path):
    header = [h for h in HEADER if h != "lap_time_seconds"]
    path = write_csv(tmp_path / "laps.csv", [make_row()], header=header)

    with pytest.raises(seed.SeedError, match="lap_time_seconds"):
        seed.load_plan(path, 2099, 7, ["RACE"])


def test_load_plan_skips_invalid_rows_and_counts_them(tmp_path):
    rows = [
        make_row(lap_number=1),
        make_row(lap_number=2, lap_time_seconds="0"),
        make_row(lap_number=3, lap_time_seconds=""),
        make_row(lap_number=4, lap_time_seconds="abc"),
        make_row(lap_number=0),
        make_row(lap_number="x"),
        make_row(lap_number=6, driver_name=""),
    ]
    plan = seed.load_plan(write_csv(tmp_path / "laps.csv", rows), 2099, 7, ["RACE"])

    assert len(plan.laps) == 1
    assert plan.skipped[seed.BAD_LAP_TIME] == 3
    assert plan.skipped[seed.BAD_LAP_NUMBER] == 2
    assert plan.skipped[seed.BAD_DRIVER_OR_TEAM] == 1


def test_load_plan_missing_or_nonpositive_sectors_become_none(tmp_path):
    rows = [
        make_row(
            sector_1_time_seconds="",
            sector_2_time_seconds="-1",
            sector_3_time_seconds="26.1",
        )
    ]
    plan = seed.load_plan(write_csv(tmp_path / "laps.csv", rows), 2099, 7, ["RACE"])

    lap = plan.laps[0]
    assert lap.sector_1 is None
    assert lap.sector_2 is None
    assert lap.sector_3 == 26.1


def test_load_plan_drops_duplicate_rows(tmp_path):
    rows = [make_row(lap_number=1), make_row(lap_number=1, lap_time_seconds="70.0")]
    plan = seed.load_plan(write_csv(tmp_path / "laps.csv", rows), 2099, 7, ["RACE"])

    assert len(plan.laps) == 1
    assert plan.laps[0].lap_time == 80.5
    assert plan.skipped[seed.DUPLICATE_ROW] == 1


def test_load_plan_no_usable_laps_raises(tmp_path):
    rows = [make_row(lap_time_seconds="0")]

    with pytest.raises(seed.SeedError, match="No usable"):
        seed.load_plan(write_csv(tmp_path / "laps.csv", rows), 2099, 7, ["RACE"])


def test_load_plan_inconsistent_race_details_raise(tmp_path):
    rows = [make_row(lap_number=1), make_row(lap_number=2, track_name="Other Circuit")]

    with pytest.raises(seed.SeedError, match="more than one"):
        seed.load_plan(write_csv(tmp_path / "laps.csv", rows), 2099, 7, ["RACE"])


def test_load_plan_rejects_bad_race_date(tmp_path):
    rows = [make_row(race_date="01/06/2099")]

    with pytest.raises(seed.SeedError, match="race_date"):
        seed.load_plan(write_csv(tmp_path / "laps.csv", rows), 2099, 7, ["RACE"])


def test_load_plan_blank_nationality_becomes_unknown_with_warning(tmp_path):
    rows = [make_row(driver_nationality="")]
    plan = seed.load_plan(write_csv(tmp_path / "laps.csv", rows), 2099, 7, ["RACE"])

    assert plan.drivers["Driver One"] == "Unknown"
    assert any("nationality" in w for w in plan.warnings)


# --------------------------------------------------------------------------
# seed: database writes (in-memory SQLite)
# --------------------------------------------------------------------------


def test_seed_inserts_everything(csv_path, seed_db):
    plan = seed.load_plan(csv_path, 2099, 7, ["RACE", "QUALIFYING"])

    inserted, existing = seed.seed(seed_db, plan)
    seed_db.commit()

    assert inserted == {
        "tracks": 1,
        "races": 1,
        "sessions": 2,
        "teams": 2,
        "drivers": 2,
        "laps": 4,
    }
    assert sum(existing.values()) == 0

    race = seed_db.scalars(select(RaceModel)).one()
    assert (race.season, race.round_number) == (2099, 7)
    assert str(race.race_date) == "2099-06-01"
    assert {s.session_type for s in seed_db.scalars(select(SessionModel))} == {
        "RACE",
        "QUALIFYING",
    }


def test_seed_puts_laps_in_the_right_session(csv_path, seed_db):
    plan = seed.load_plan(csv_path, 2099, 7, ["RACE", "QUALIFYING"])
    seed.seed(seed_db, plan)
    seed_db.commit()

    def laps_in(session_type):
        return seed_db.scalar(
            select(func.count())
            .select_from(LapModel)
            .join(SessionModel, LapModel.session_id == SessionModel.session_id)
            .where(SessionModel.session_type == session_type)
        )

    assert laps_in("RACE") == 3
    assert laps_in("QUALIFYING") == 1


def test_seed_stores_missing_sectors_as_null(tmp_path, seed_db):
    rows = [make_row(sector_1_time_seconds="", sector_2_time_seconds="30.0")]
    plan = seed.load_plan(write_csv(tmp_path / "laps.csv", rows), 2099, 7, ["RACE"])
    seed.seed(seed_db, plan)
    seed_db.commit()

    lap = seed_db.scalars(select(LapModel)).one()
    assert lap.sector_1_time_seconds is None
    assert lap.sector_2_time_seconds == 30.0


def test_seed_is_idempotent(csv_path, seed_db):
    plan = seed.load_plan(csv_path, 2099, 7, ["RACE", "QUALIFYING"])
    seed.seed(seed_db, plan)
    seed_db.commit()

    inserted, existing = seed.seed(seed_db, plan)
    seed_db.commit()

    assert sum(inserted.values()) == 0
    assert existing["laps"] == 4
    assert existing["tracks"] == 1
    assert count(seed_db, LapModel) == 4
    assert count(seed_db, DriverModel) == 2
    assert count(seed_db, TeamModel) == 2


def test_seed_reuses_an_existing_track(csv_path, seed_db):
    seed_db.add(
        TrackModel(
            name="Test Circuit",
            country="Elsewhere",
            length_km=1.0,
            number_of_corners=1,
        )
    )
    seed_db.commit()

    plan = seed.load_plan(csv_path, 2099, 7, ["RACE"])
    inserted, existing = seed.seed(seed_db, plan)
    seed_db.commit()

    assert inserted["tracks"] == 0
    assert existing["tracks"] == 1
    assert count(seed_db, TrackModel) == 1
    track = seed_db.scalars(select(TrackModel)).one()
    assert seed_db.scalars(select(RaceModel)).one().track_id == track.track_id


# --------------------------------------------------------------------------
# Target safety helpers
# --------------------------------------------------------------------------


def test_describe_target_hides_credentials():
    host, db_name = seed.describe_target(
        "postgresql+pg8000://user:s3cret@ep-example.neon.tech:5432/neondb"
    )

    assert host == "ep-example.neon.tech:5432"
    assert db_name == "neondb"
    assert "s3cret" not in host + db_name


@pytest.mark.parametrize(
    "url, expected",
    [
        ("postgresql+pg8000://u:p@localhost:5432/db", True),
        ("postgresql+pg8000://u:p@127.0.0.1/db", True),
        ("sqlite://", True),
        (REMOTE_URL, False),
    ],
)
def test_is_local(url, expected):
    assert seed.is_local(url) is expected


# --------------------------------------------------------------------------
# main(): confirmation, dry run, localhost refusal
# --------------------------------------------------------------------------


@pytest.fixture()
def remote_target(monkeypatch, seed_session_factory):
    monkeypatch.setattr(seed, "get_database_url", lambda: REMOTE_URL)
    monkeypatch.setattr(seed, "get_session_factory", lambda: seed_session_factory)


def base_args(csv_path, *extra):
    return ["--season", "2099", "--round", "7", "--csv", str(csv_path), *extra]


def test_main_requires_season_and_round():
    with pytest.raises(SystemExit):
        seed.main([])


def test_main_refuses_to_write_without_yes(
    csv_path, remote_target, seed_session_factory, capsys
):
    exit_code = seed.main(base_args(csv_path))

    out = capsys.readouterr().out
    assert exit_code == 1
    assert "--yes" in out
    assert "ep-example.neon.tech" in out
    assert "s3cret" not in out
    with seed_session_factory() as check:
        assert count(check, LapModel) == 0


def test_main_without_yes_never_opens_a_session(csv_path, monkeypatch):
    monkeypatch.setattr(seed, "get_database_url", lambda: REMOTE_URL)

    def fail():
        raise AssertionError("session factory must not be used without --yes")

    monkeypatch.setattr(seed, "get_session_factory", fail)

    assert seed.main(base_args(csv_path)) == 1


def test_main_dry_run_rolls_back(csv_path, remote_target, seed_session_factory, capsys):
    exit_code = seed.main(base_args(csv_path, "--sessions", "RACE", "--dry-run"))

    out = capsys.readouterr().out
    assert exit_code == 0
    assert "DRY RUN" in out
    assert "ep-example.neon.tech" in out
    assert "s3cret" not in out
    with seed_session_factory() as check:
        assert count(check, LapModel) == 0
        assert count(check, TrackModel) == 0


def test_main_commits_with_yes(csv_path, remote_target, seed_session_factory, capsys):
    exit_code = seed.main(
        base_args(csv_path, "--sessions", "RACE", "QUALIFYING", "--yes")
    )

    out = capsys.readouterr().out
    assert exit_code == 0
    assert "Total new rows" in out
    assert "s3cret" not in out
    with seed_session_factory() as check:
        assert count(check, LapModel) == 4


def test_main_refuses_localhost_unless_allowed(
    csv_path, monkeypatch, seed_session_factory, capsys
):
    local_url = "postgresql+pg8000://user:pw@localhost:5432/db"
    monkeypatch.setattr(seed, "get_database_url", lambda: local_url)
    monkeypatch.setattr(seed, "get_session_factory", lambda: seed_session_factory)

    refused = seed.main(base_args(csv_path, "--yes"))
    out = capsys.readouterr().out
    assert refused == 1
    assert "--allow-local" in out
    with seed_session_factory() as check:
        assert count(check, LapModel) == 0

    allowed = seed.main(base_args(csv_path, "--yes", "--allow-local"))
    assert allowed == 0
    with seed_session_factory() as check:
        assert count(check, LapModel) == 3


def test_main_reports_csv_problems_as_errors(tmp_path, capsys):
    exit_code = seed.main(
        ["--season", "2099", "--round", "7", "--csv", str(tmp_path / "missing.csv")]
    )

    assert exit_code == 1
    assert "Error:" in capsys.readouterr().out