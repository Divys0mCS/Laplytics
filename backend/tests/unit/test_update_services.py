"""Service-layer tests for the update methods, including field-presence rules.

They mirror the existing service test style: a MagicMock session and a mocked
repository lookup, asserting commit/refresh/rollback behaviour without a real
database.
"""

import sqlite3
from datetime import date
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database.base import Base
from app.database.models.driver import DriverModel
from app.database.models.lap import LapModel
from app.database.models.race import RaceModel
from app.database.models.session import SessionModel
from app.database.models.team import TeamModel
from app.database.models.track import TrackModel
from app.database.services.driver_service import DriverService
from app.database.services.lap_service import LapService
from app.database.services.race_service import RaceService
from app.database.services.session_service import (
    SESSION_UNIQUE_CONSTRAINT,
    SessionAlreadyExistsError,
    SessionService,
    _is_unique_violation,
)
from app.database.services.team_service import TeamService
from app.database.services.track_service import TrackService


def make_driver() -> DriverModel:
    return DriverModel(driver_id=1, name="Max Verstappen", nationality="Dutch")


def make_team() -> TeamModel:
    return TeamModel(team_id=1, name="Red Bull Racing", base_country="Austria")


def make_track() -> TrackModel:
    return TrackModel(
        track_id=1,
        name="Silverstone",
        country="United Kingdom",
        length_km=5.891,
        number_of_corners=18,
    )


def make_session() -> SessionModel:
    return SessionModel(session_id=1, race_id=1, session_type="RACE")


def make_lap() -> LapModel:
    return LapModel(
        lap_id=1,
        session_id=1,
        driver_id=1,
        team_id=1,
        lap_number=1,
        lap_time_seconds=90.0,
        sector_1_time_seconds=30.0,
        sector_2_time_seconds=31.0,
        sector_3_time_seconds=29.0,
    )


def make_race() -> RaceModel:
    return RaceModel(
        race_id=1,
        name="British Grand Prix",
        season=2024,
        round_number=10,
        track_id=1,
        race_date=date(2024, 7, 7),
    )


def service_with(service_class, entity):
    db = MagicMock()
    service = service_class(db)
    service.repository.get_by_id = MagicMock(return_value=entity)
    return service, db


def integrity_error(original: Exception) -> IntegrityError:
    return IntegrityError("UPDATE sessions", {}, original)


class Pg8000Error(Exception):
    """Mimics pg8000's DBAPI IntegrityError: the server error dict as args[0]."""

    def __init__(self, sqlstate: str, constraint: str | None = None) -> None:
        fields = {"C": sqlstate, "M": "server message"}
        if constraint is not None:
            fields["n"] = constraint
        super().__init__(fields)


class Psycopg2Error(Exception):
    """Mimics psycopg2: pgcode plus diag.constraint_name."""

    def __init__(self, pgcode: str, constraint: str) -> None:
        super().__init__("psycopg2 error")
        self.pgcode = pgcode
        self.diag = SimpleNamespace(constraint_name=constraint)


class Psycopg3Error(Exception):
    """Mimics psycopg3: sqlstate plus diag.constraint_name."""

    def __init__(self, sqlstate: str, constraint: str) -> None:
        super().__init__("psycopg3 error")
        self.sqlstate = sqlstate
        self.diag = SimpleNamespace(constraint_name=constraint)


UNIQUE_CASES = [
    pytest.param(
        Pg8000Error("23505", SESSION_UNIQUE_CONSTRAINT),
        True,
        id="pg8000-intended-constraint",
    ),
    pytest.param(
        Pg8000Error("23505", "uq_sessions_some_other_constraint"),
        False,
        id="pg8000-23505-other-constraint",
    ),
    pytest.param(
        Pg8000Error("23505"),
        False,
        id="pg8000-23505-without-constraint-name",
    ),
    pytest.param(
        Pg8000Error("23514", "ck_sessions_session_type_valid"),
        False,
        id="pg8000-check-violation",
    ),
    pytest.param(
        Pg8000Error("23503", "sessions_race_id_fkey"),
        False,
        id="pg8000-foreign-key-violation",
    ),
    pytest.param(
        Psycopg2Error("23505", SESSION_UNIQUE_CONSTRAINT),
        True,
        id="psycopg2-intended-constraint",
    ),
    pytest.param(
        Psycopg2Error("23505", "uq_sessions_some_other_constraint"),
        False,
        id="psycopg2-other-constraint",
    ),
    pytest.param(
        Psycopg3Error("23505", SESSION_UNIQUE_CONSTRAINT),
        True,
        id="psycopg3-intended-constraint",
    ),
    pytest.param(
        Psycopg3Error("23505", "uq_sessions_some_other_constraint"),
        False,
        id="psycopg3-other-constraint",
    ),
    pytest.param(
        sqlite3.IntegrityError(
            "UNIQUE constraint failed: sessions.race_id, sessions.session_type"
        ),
        True,
        id="sqlite-intended-columns",
    ),
    pytest.param(
        sqlite3.IntegrityError(
            "UNIQUE constraint failed: sessions.session_id"
        ),
        False,
        id="sqlite-primary-key",
    ),
    pytest.param(
        sqlite3.IntegrityError(
            "UNIQUE constraint failed: sessions.race_id, sessions.name"
        ),
        False,
        id="sqlite-unrelated-unique-columns",
    ),
    pytest.param(
        sqlite3.IntegrityError(
            "CHECK constraint failed: ck_sessions_session_type_valid"
        ),
        False,
        id="sqlite-check",
    ),
    pytest.param(
        sqlite3.IntegrityError(
            "FOREIGN KEY constraint failed"
        ),
        False,
        id="sqlite-foreign-key",
    ),
]


@pytest.mark.parametrize(("original", "expected"), UNIQUE_CASES)
def test_is_unique_violation_matches_only_the_session_constraint(
    original, expected
):
    assert _is_unique_violation(integrity_error(original)) is expected


# --------------------------------------------------------------------------
# DriverService.update_driver
# --------------------------------------------------------------------------


def test_update_driver_applies_only_fields_in_fields_set():
    driver = make_driver()
    service, db = service_with(DriverService, driver)

    result = service.update_driver(
        driver_id=1,
        name="Charles Leclerc",
        nationality=None,
        fields_set={"name"},
    )

    assert result.name == "Charles Leclerc"
    assert result.nationality == "Dutch"
    db.commit.assert_called_once_with()


def test_update_driver_applies_both_fields():
    driver = make_driver()
    service, db = service_with(DriverService, driver)

    result = service.update_driver(
        driver_id=1,
        name="Charles Leclerc",
        nationality="Monegasque",
        fields_set={"name", "nationality"},
    )

    assert result.name == "Charles Leclerc"
    assert result.nationality == "Monegasque"
    db.refresh.assert_called_once_with(driver)


def test_update_driver_rejects_null_for_non_nullable_field():
    driver = make_driver()
    service, db = service_with(DriverService, driver)

    with pytest.raises(ValueError, match="name cannot be null"):
        service.update_driver(driver_id=1, name=None, fields_set={"name"})

    db.commit.assert_not_called()


def test_update_driver_without_fields_set_keeps_backward_compatible_behaviour():
    driver = make_driver()
    service, db = service_with(DriverService, driver)

    result = service.update_driver(driver_id=1, nationality="Belgian")

    assert result.name == "Max Verstappen"
    assert result.nationality == "Belgian"
    db.commit.assert_called_once_with()


def test_update_driver_returns_none_when_missing():
    service, db = service_with(DriverService, None)

    assert service.update_driver(
        driver_id=999, name="Nobody", fields_set={"name"}
    ) is None
    db.commit.assert_not_called()


def test_update_driver_rolls_back_when_commit_fails():
    driver = make_driver()
    service, db = service_with(DriverService, driver)
    db.commit.side_effect = RuntimeError("database error")

    with pytest.raises(RuntimeError, match="database error"):
        service.update_driver(driver_id=1, name="New", fields_set={"name"})

    db.rollback.assert_called_once_with()
    db.refresh.assert_not_called()


# --------------------------------------------------------------------------
# TeamService.update_team
# --------------------------------------------------------------------------


def test_update_team_applies_only_fields_in_fields_set():
    team = make_team()
    service, db = service_with(TeamService, team)

    result = service.update_team(
        team_id=1,
        name=None,
        base_country="Italy",
        fields_set={"base_country"},
    )

    assert result.name == "Red Bull Racing"
    assert result.base_country == "Italy"
    db.commit.assert_called_once_with()


def test_update_team_rejects_null_for_non_nullable_field():
    service, db = service_with(TeamService, make_team())

    with pytest.raises(ValueError, match="base_country cannot be null"):
        service.update_team(
            team_id=1,
            base_country=None,
            fields_set={"base_country"},
        )

    db.commit.assert_not_called()


def test_update_team_returns_none_when_missing():
    service, db = service_with(TeamService, None)

    assert service.update_team(
        team_id=999, name="Nobody", fields_set={"name"}
    ) is None
    db.commit.assert_not_called()


# --------------------------------------------------------------------------
# TrackService.update_track
# --------------------------------------------------------------------------


def test_update_track_applies_only_fields_in_fields_set():
    track = make_track()
    service, db = service_with(TrackService, track)

    result = service.update_track(
        track_id=1,
        name=None,
        country="England",
        fields_set={"country"},
    )

    assert result.name == "Silverstone"
    assert result.country == "England"


def test_update_track_rejects_null_for_non_nullable_field():
    service, db = service_with(TrackService, make_track())

    with pytest.raises(ValueError, match="country cannot be null"):
        service.update_track(track_id=1, country=None, fields_set={"country"})

    db.commit.assert_not_called()


# --------------------------------------------------------------------------
# SessionService.update_session
# --------------------------------------------------------------------------


def test_update_session_applies_fields_in_fields_set():
    session = make_session()
    service, db = service_with(SessionService, session)

    result = service.update_session(
        session_id=1,
        session_type="QUALIFYING",
        fields_set={"session_type"},
    )

    assert result.session_type == "QUALIFYING"
    db.commit.assert_called_once_with()
    db.refresh.assert_called_once_with(session)


def test_update_session_rejects_null_for_non_nullable_field():
    service, db = service_with(SessionService, make_session())

    with pytest.raises(ValueError, match="session_type cannot be null"):
        service.update_session(
            session_id=1,
            session_type=None,
            fields_set={"session_type"},
        )

    db.commit.assert_not_called()


def test_update_session_returns_none_when_missing():
    service, db = service_with(SessionService, None)

    assert service.update_session(
        session_id=999,
        session_type="RACE",
        fields_set={"session_type"},
    ) is None
    db.commit.assert_not_called()


def test_update_session_maps_sqlite_unique_violation_to_conflict():
    session = make_session()
    service, db = service_with(SessionService, session)
    db.commit.side_effect = integrity_error(
        sqlite3.IntegrityError(
            "UNIQUE constraint failed: "
            "sessions.race_id, sessions.session_type"
        )
    )

    with pytest.raises(SessionAlreadyExistsError, match="already exists"):
        service.update_session(
            session_id=1,
            session_type="QUALIFYING",
            fields_set={"session_type"},
        )

    db.rollback.assert_called_once_with()
    db.refresh.assert_not_called()


def test_update_session_maps_pg8000_unique_violation_to_conflict():
    session = make_session()
    service, db = service_with(SessionService, session)
    db.commit.side_effect = integrity_error(
        Pg8000Error("23505", SESSION_UNIQUE_CONSTRAINT)
    )

    with pytest.raises(SessionAlreadyExistsError, match="already exists"):
        service.update_session(
            session_id=1,
            session_type="QUALIFYING",
            fields_set={"session_type"},
        )

    db.rollback.assert_called_once_with()


@pytest.mark.parametrize(
    "original",
    [
        pytest.param(
            Pg8000Error("23505", "uq_sessions_some_other_constraint"),
            id="pg8000-other-unique-constraint",
        ),
        pytest.param(
            Pg8000Error("23514", "ck_sessions_session_type_valid"),
            id="pg8000-check-violation",
        ),
        pytest.param(
            Pg8000Error("23503", "sessions_race_id_fkey"),
            id="pg8000-foreign-key-violation",
        ),
    ],
)
def test_update_session_propagates_non_session_pg_integrity_errors(
    original,
):
    session = make_session()
    service, db = service_with(SessionService, session)
    db.commit.side_effect = integrity_error(original)

    with pytest.raises(IntegrityError) as raised:
        service.update_session(
            session_id=1,
            session_type="QUALIFYING",
            fields_set={"session_type"},
        )

    assert raised.value.orig is original
    db.rollback.assert_called_once_with()


def test_update_session_propagates_check_violation():
    session = make_session()
    service, db = service_with(SessionService, session)
    db.commit.side_effect = integrity_error(
        Exception("CHECK constraint failed: ck_sessions_session_type_valid")
    )

    with pytest.raises(IntegrityError):
        service.update_session(
            session_id=1,
            session_type="QUALIFYING",
            fields_set={"session_type"},
        )

    db.rollback.assert_called_once_with()


def test_update_session_propagates_foreign_key_violation():
    session = make_session()
    service, db = service_with(SessionService, session)
    db.commit.side_effect = integrity_error(
        Exception("FOREIGN KEY constraint failed")
    )

    with pytest.raises(IntegrityError):
        service.update_session(
            session_id=1,
            session_type="QUALIFYING",
            fields_set={"session_type"},
        )

    db.rollback.assert_called_once_with()


def test_update_session_propagates_unrecognised_integrity_failure():
    session = make_session()
    service, db = service_with(SessionService, session)
    db.commit.side_effect = integrity_error(
        Exception("some other integrity failure")
    )

    with pytest.raises(IntegrityError):
        service.update_session(
            session_id=1,
            session_type="QUALIFYING",
            fields_set={"session_type"},
        )

    db.rollback.assert_called_once_with()


# --------------------------------------------------------------------------
# LapService.update_lap
# --------------------------------------------------------------------------


def test_update_lap_applies_all_fields():
    lap = make_lap()
    service, db = service_with(LapService, lap)

    result = service.update_lap(
        lap_id=1,
        lap_time_seconds=88.5,
        sector_1_time_seconds=29.5,
        sector_2_time_seconds=30.0,
        sector_3_time_seconds=29.0,
        fields_set={
            "lap_time_seconds",
            "sector_1_time_seconds",
            "sector_2_time_seconds",
            "sector_3_time_seconds",
        },
    )

    assert result.lap_time_seconds == 88.5
    assert result.sector_1_time_seconds == 29.5
    assert result.sector_2_time_seconds == 30.0
    assert result.sector_3_time_seconds == 29.0
    db.refresh.assert_called_once_with(lap)


def test_update_lap_keeps_omitted_sectors():
    lap = make_lap()
    service, db = service_with(LapService, lap)

    result = service.update_lap(
        lap_id=1,
        lap_time_seconds=88.5,
        fields_set={"lap_time_seconds"},
    )

    assert result.lap_time_seconds == 88.5
    assert result.sector_1_time_seconds == 30.0
    assert result.sector_2_time_seconds == 31.0
    assert result.sector_3_time_seconds == 29.0
    db.commit.assert_called_once_with()


def test_update_lap_clears_sector_supplied_as_null():
    lap = make_lap()
    service, db = service_with(LapService, lap)

    result = service.update_lap(
        lap_id=1,
        sector_1_time_seconds=None,
        fields_set={"sector_1_time_seconds"},
    )

    assert result.sector_1_time_seconds is None
    assert result.sector_2_time_seconds == 31.0
    db.commit.assert_called_once_with()


def test_update_lap_rejects_null_for_lap_time():
    service, db = service_with(LapService, make_lap())

    with pytest.raises(ValueError, match="lap_time_seconds cannot be null"):
        service.update_lap(
            lap_id=1,
            lap_time_seconds=None,
            fields_set={"lap_time_seconds"},
        )

    db.commit.assert_not_called()


def test_update_lap_returns_none_when_missing():
    service, db = service_with(LapService, None)

    assert service.update_lap(
        lap_id=999,
        lap_time_seconds=90.0,
        fields_set={"lap_time_seconds"},
    ) is None
    db.commit.assert_not_called()


def test_update_lap_rolls_back_when_commit_fails():
    lap = make_lap()
    service, db = service_with(LapService, lap)
    db.commit.side_effect = RuntimeError("database error")

    with pytest.raises(RuntimeError, match="database error"):
        service.update_lap(
            lap_id=1,
            lap_time_seconds=91.0,
            fields_set={"lap_time_seconds"},
        )

    db.rollback.assert_called_once_with()
    db.refresh.assert_not_called()


# --------------------------------------------------------------------------
# RaceService.update_race
# --------------------------------------------------------------------------


def test_update_race_applies_only_fields_in_fields_set():
    race = make_race()
    service, db = service_with(RaceService, race)

    result = service.update_race(
        race_id=1,
        name=None,
        season=2025,
        round_number=None,
        fields_set={"season"},
    )

    assert result.name == "British Grand Prix"
    assert result.season == 2025
    assert result.round_number == 10
    db.commit.assert_called_once_with()


def test_update_race_rejects_null_for_non_nullable_field():
    service, db = service_with(RaceService, make_race())

    with pytest.raises(ValueError, match="season cannot be null"):
        service.update_race(race_id=1, season=None, fields_set={"season"})

    db.commit.assert_not_called()


def test_update_race_is_backward_compatible_without_fields_set():
    race = make_race()
    service, db = service_with(RaceService, race)

    result = service.update_race(race_id=1, round_number=12)

    assert result.round_number == 12
    assert result.name == "British Grand Prix"
    db.commit.assert_called_once_with()


def test_update_race_returns_none_when_missing():
    service, db = service_with(RaceService, None)

    assert service.update_race(
        race_id=999, name="Nobody", fields_set={"name"}
    ) is None
    db.commit.assert_not_called()


# --------------------------------------------------------------------------
# Real SQLite sessions: constraint behaviour and persistence
# --------------------------------------------------------------------------


@pytest.fixture()
def sqlite_db():
    engine = create_engine(
        "sqlite://",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    yield session
    session.close()
    engine.dispose()


def seed_two_sessions(session):
    track = TrackModel(
        name="Test Circuit",
        country="Testland",
        length_km=4.0,
        number_of_corners=10,
    )
    session.add(track)
    session.commit()

    race = RaceModel(
        name="Test Grand Prix",
        season=2024,
        round_number=1,
        track_id=track.track_id,
        race_date=date(2024, 1, 1),
    )
    session.add(race)
    session.commit()

    first = SessionModel(race_id=race.race_id, session_type="RACE")
    second = SessionModel(race_id=race.race_id, session_type="QUALIFYING")
    session.add_all([first, second])
    session.commit()

    return first, second


def test_update_session_duplicate_against_real_sqlite(sqlite_db):
    first, _ = seed_two_sessions(sqlite_db)

    with pytest.raises(SessionAlreadyExistsError, match="already exists"):
        SessionService(sqlite_db).update_session(
            first.session_id,
            session_type="QUALIFYING",
            fields_set={"session_type"},
        )

    sqlite_db.expire_all()
    assert sqlite_db.get(SessionModel, first.session_id).session_type == "RACE"
    assert sqlite_db.scalar(
        select(func.count()).select_from(SessionModel)
    ) == 2


def test_update_session_check_violation_against_real_sqlite(sqlite_db):
    first, _ = seed_two_sessions(sqlite_db)

    with pytest.raises(IntegrityError):
        SessionService(sqlite_db).update_session(
            first.session_id,
            session_type="FP4",
            fields_set={"session_type"},
        )

    sqlite_db.expire_all()
    assert sqlite_db.get(SessionModel, first.session_id).session_type == "RACE"


def test_update_session_is_usable_after_conflict(sqlite_db):
    first, second = seed_two_sessions(sqlite_db)

    with pytest.raises(SessionAlreadyExistsError):
        SessionService(sqlite_db).update_session(
            first.session_id,
            session_type="QUALIFYING",
            fields_set={"session_type"},
        )

    updated = SessionService(sqlite_db).update_session(
        second.session_id,
        session_type="SPRINT",
        fields_set={"session_type"},
    )

    assert updated is not None
    assert updated.session_type == "SPRINT"
    sqlite_db.expire_all()
    assert (
        sqlite_db.get(SessionModel, second.session_id).session_type
        == "SPRINT"
    )


def test_update_session_is_usable_after_check_failure(sqlite_db):
    first, _ = seed_two_sessions(sqlite_db)

    with pytest.raises(IntegrityError):
        SessionService(sqlite_db).update_session(
            first.session_id,
            session_type="FP4",
            fields_set={"session_type"},
        )

    updated = SessionService(sqlite_db).update_session(
        first.session_id,
        session_type="SPRINT",
        fields_set={"session_type"},
    )

    assert updated is not None
    assert updated.session_type == "SPRINT"


def test_update_lap_clears_sector_against_real_sqlite(sqlite_db):
    first, _ = seed_two_sessions(sqlite_db)

    driver = DriverModel(name="Driver One", nationality="Testish")
    team = TeamModel(name="Team Alpha", base_country="Testland")
    sqlite_db.add_all([driver, team])
    sqlite_db.commit()

    lap = LapModel(
        session_id=first.session_id,
        driver_id=driver.driver_id,
        team_id=team.team_id,
        lap_number=1,
        lap_time_seconds=90.0,
        sector_1_time_seconds=30.0,
        sector_2_time_seconds=31.0,
        sector_3_time_seconds=29.0,
    )
    sqlite_db.add(lap)
    sqlite_db.commit()

    LapService(sqlite_db).update_lap(
        lap.lap_id,
        sector_1_time_seconds=None,
        fields_set={"sector_1_time_seconds"},
    )

    sqlite_db.expire_all()
    stored = sqlite_db.get(LapModel, lap.lap_id)
    assert stored.sector_1_time_seconds is None
    assert stored.sector_2_time_seconds == 31.0
    assert stored.sector_3_time_seconds == 29.0
