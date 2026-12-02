"""Route-level regression tests for the six PUT endpoints.

The service dependency is replaced, so these tests verify request validation,
field-presence forwarding, status codes and error mapping without a database.
"""

from datetime import date
from unittest.mock import MagicMock

from fastapi.testclient import TestClient

from app.api.dependencies import (
    get_driver_service,
    get_lap_service,
    get_race_service,
    get_session_service,
    get_team_service,
    get_track_service,
)
from app.database.models.driver import DriverModel
from app.database.models.lap import LapModel
from app.database.models.race import RaceModel
from app.database.models.session import SessionModel
from app.database.models.team import TeamModel
from app.database.models.track import TrackModel
from app.database.services.session_service import SessionAlreadyExistsError
from app.main import app


client = TestClient(app)


def make_driver(**overrides) -> DriverModel:
    values = {
        "driver_id": 1,
        "name": "Max Verstappen",
        "nationality": "Dutch",
    }
    values.update(overrides)
    return DriverModel(**values)


def make_team(**overrides) -> TeamModel:
    values = {
        "team_id": 1,
        "name": "Red Bull Racing",
        "base_country": "Austria",
    }
    values.update(overrides)
    return TeamModel(**values)


def make_track(**overrides) -> TrackModel:
    values = {
        "track_id": 1,
        "name": "Silverstone",
        "country": "United Kingdom",
        "length_km": 5.891,
        "number_of_corners": 18,
    }
    values.update(overrides)
    return TrackModel(**values)


def make_session(**overrides) -> SessionModel:
    values = {
        "session_id": 1,
        "race_id": 1,
        "session_type": "RACE",
    }
    values.update(overrides)
    return SessionModel(**values)


def make_lap(**overrides) -> LapModel:
    values = {
        "lap_id": 1,
        "session_id": 1,
        "driver_id": 1,
        "team_id": 1,
        "lap_number": 1,
        "lap_time_seconds": 90.0,
        "sector_1_time_seconds": 30.0,
        "sector_2_time_seconds": 31.0,
        "sector_3_time_seconds": 29.0,
    }
    values.update(overrides)
    return LapModel(**values)


def make_race(**overrides) -> RaceModel:
    values = {
        "race_id": 1,
        "name": "British Grand Prix",
        "season": 2024,
        "round_number": 10,
        "track_id": 1,
        "race_date": date(2024, 7, 7),
    }
    values.update(overrides)
    return RaceModel(**values)


# --------------------------------------------------------------------------
# PUT /drivers/{driver_id}
# --------------------------------------------------------------------------


def test_put_driver_forwards_provided_fields():
    service = MagicMock()
    service.update_driver.return_value = make_driver(
        name="Charles Leclerc",
        nationality="Monegasque",
    )

    app.dependency_overrides[get_driver_service] = lambda: service

    try:
        response = client.put(
            "/api/v1/drivers/1",
            json={"name": "Charles Leclerc", "nationality": "Monegasque"},
        )

        assert response.status_code == 200
        assert response.json()["nationality"] == "Monegasque"

        service.update_driver.assert_called_once_with(
            driver_id=1,
            name="Charles Leclerc",
            nationality="Monegasque",
            fields_set={"name", "nationality"},
        )
    finally:
        app.dependency_overrides.clear()


def test_put_driver_forwards_presence_for_omitted_field():
    service = MagicMock()
    service.update_driver.return_value = make_driver(name="Charles Leclerc")

    app.dependency_overrides[get_driver_service] = lambda: service

    try:
        response = client.put(
            "/api/v1/drivers/1",
            json={"name": "Charles Leclerc"},
        )

        assert response.status_code == 200

        service.update_driver.assert_called_once_with(
            driver_id=1,
            name="Charles Leclerc",
            nationality=None,
            fields_set={"name"},
        )
    finally:
        app.dependency_overrides.clear()


def test_put_driver_returns_404_when_missing():
    service = MagicMock()
    service.update_driver.return_value = None

    app.dependency_overrides[get_driver_service] = lambda: service

    try:
        response = client.put("/api/v1/drivers/999", json={"name": "Nobody"})

        assert response.status_code == 404
        assert response.json()["detail"] == "Driver 999 not found"
    finally:
        app.dependency_overrides.clear()


def test_put_driver_rejects_empty_payload():
    service = MagicMock()

    app.dependency_overrides[get_driver_service] = lambda: service

    try:
        response = client.put("/api/v1/drivers/1", json={})

        assert response.status_code == 422
        service.update_driver.assert_not_called()
    finally:
        app.dependency_overrides.clear()


def test_put_driver_rejects_explicit_null_for_non_nullable_field():
    service = MagicMock()

    app.dependency_overrides[get_driver_service] = lambda: service

    try:
        response = client.put("/api/v1/drivers/1", json={"name": None})

        assert response.status_code == 422
        service.update_driver.assert_not_called()
    finally:
        app.dependency_overrides.clear()


def test_put_driver_rejects_unknown_field():
    service = MagicMock()

    app.dependency_overrides[get_driver_service] = lambda: service

    try:
        response = client.put(
            "/api/v1/drivers/1",
            json={"name": "Example", "nickname": "Unknown"},
        )

        assert response.status_code == 422
        service.update_driver.assert_not_called()
    finally:
        app.dependency_overrides.clear()


def test_put_driver_rejects_blank_name():
    service = MagicMock()

    app.dependency_overrides[get_driver_service] = lambda: service

    try:
        response = client.put("/api/v1/drivers/1", json={"name": "   "})

        assert response.status_code == 422
        service.update_driver.assert_not_called()
    finally:
        app.dependency_overrides.clear()


# --------------------------------------------------------------------------
# PUT /teams/{team_id}
# --------------------------------------------------------------------------


def test_put_team_forwards_provided_fields():
    service = MagicMock()
    service.update_team.return_value = make_team(
        name="Ferrari",
        base_country="Italy",
    )

    app.dependency_overrides[get_team_service] = lambda: service

    try:
        response = client.put(
            "/api/v1/teams/1",
            json={"name": "Ferrari", "base_country": "Italy"},
        )

        assert response.status_code == 200
        assert response.json()["base_country"] == "Italy"

        service.update_team.assert_called_once_with(
            team_id=1,
            name="Ferrari",
            base_country="Italy",
            fields_set={"name", "base_country"},
        )
    finally:
        app.dependency_overrides.clear()


def test_put_team_returns_404_when_missing():
    service = MagicMock()
    service.update_team.return_value = None

    app.dependency_overrides[get_team_service] = lambda: service

    try:
        response = client.put("/api/v1/teams/999", json={"name": "Nobody"})

        assert response.status_code == 404
        assert response.json()["detail"] == "Team 999 not found"
    finally:
        app.dependency_overrides.clear()


def test_put_team_rejects_empty_payload():
    service = MagicMock()

    app.dependency_overrides[get_team_service] = lambda: service

    try:
        response = client.put("/api/v1/teams/1", json={})

        assert response.status_code == 422
        service.update_team.assert_not_called()
    finally:
        app.dependency_overrides.clear()


def test_put_team_rejects_unknown_field():
    service = MagicMock()

    app.dependency_overrides[get_team_service] = lambda: service

    try:
        response = client.put(
            "/api/v1/teams/1",
            json={"name": "Ferrari", "engine": "Unknown"},
        )

        assert response.status_code == 422
        service.update_team.assert_not_called()
    finally:
        app.dependency_overrides.clear()


# --------------------------------------------------------------------------
# PUT /tracks/{track_id}
# --------------------------------------------------------------------------


def test_put_track_forwards_provided_fields():
    service = MagicMock()
    service.update_track.return_value = make_track(country="England")

    app.dependency_overrides[get_track_service] = lambda: service

    try:
        response = client.put(
            "/api/v1/tracks/1",
            json={"name": "Silverstone", "country": "England"},
        )

        assert response.status_code == 200
        assert response.json()["country"] == "England"

        service.update_track.assert_called_once_with(
            track_id=1,
            name="Silverstone",
            country="England",
            fields_set={"name", "country"},
        )
    finally:
        app.dependency_overrides.clear()


def test_put_track_returns_404_when_missing():
    service = MagicMock()
    service.update_track.return_value = None

    app.dependency_overrides[get_track_service] = lambda: service

    try:
        response = client.put("/api/v1/tracks/999", json={"name": "Nobody"})

        assert response.status_code == 404
        assert response.json()["detail"] == "Track 999 not found"
    finally:
        app.dependency_overrides.clear()


def test_put_track_rejects_unknown_field():
    service = MagicMock()

    app.dependency_overrides[get_track_service] = lambda: service

    try:
        response = client.put(
            "/api/v1/tracks/1",
            json={"name": "Silverstone", "length_km": 6.0},
        )

        assert response.status_code == 422
        service.update_track.assert_not_called()
    finally:
        app.dependency_overrides.clear()


# --------------------------------------------------------------------------
# PUT /sessions/{session_id}
# --------------------------------------------------------------------------


def test_put_session_updates_session_type():
    service = MagicMock()
    service.update_session.return_value = make_session(session_type="QUALIFYING")

    app.dependency_overrides[get_session_service] = lambda: service

    try:
        response = client.put(
            "/api/v1/sessions/1",
            json={"session_type": "QUALIFYING"},
        )

        assert response.status_code == 200
        assert response.json()["session_type"] == "QUALIFYING"

        service.update_session.assert_called_once_with(
            session_id=1,
            session_type="QUALIFYING",
            fields_set={"session_type"},
        )
    finally:
        app.dependency_overrides.clear()


def test_put_session_returns_404_when_missing():
    service = MagicMock()
    service.update_session.return_value = None

    app.dependency_overrides[get_session_service] = lambda: service

    try:
        response = client.put(
            "/api/v1/sessions/999",
            json={"session_type": "RACE"},
        )

        assert response.status_code == 404
        assert response.json()["detail"] == "Session 999 not found"
    finally:
        app.dependency_overrides.clear()


def test_put_session_returns_409_on_duplicate_type():
    service = MagicMock()
    service.update_session.side_effect = SessionAlreadyExistsError(
        "A session of this type already exists for this race"
    )

    app.dependency_overrides[get_session_service] = lambda: service

    try:
        response = client.put(
            "/api/v1/sessions/1",
            json={"session_type": "RACE"},
        )

        assert response.status_code == 409
        assert "already exists" in response.json()["detail"]
    finally:
        app.dependency_overrides.clear()


def test_put_session_rejects_empty_payload():
    service = MagicMock()

    app.dependency_overrides[get_session_service] = lambda: service

    try:
        response = client.put("/api/v1/sessions/1", json={})

        assert response.status_code == 422
        service.update_session.assert_not_called()
    finally:
        app.dependency_overrides.clear()


def test_put_session_rejects_explicit_null_type():
    service = MagicMock()

    app.dependency_overrides[get_session_service] = lambda: service

    try:
        response = client.put(
            "/api/v1/sessions/1",
            json={"session_type": None},
        )

        assert response.status_code == 422
        service.update_session.assert_not_called()
    finally:
        app.dependency_overrides.clear()


def test_put_session_rejects_unknown_session_type():
    service = MagicMock()

    app.dependency_overrides[get_session_service] = lambda: service

    try:
        response = client.put(
            "/api/v1/sessions/1",
            json={"session_type": "FP4"},
        )

        assert response.status_code == 422
        service.update_session.assert_not_called()
    finally:
        app.dependency_overrides.clear()


def test_put_session_rejects_unknown_field():
    service = MagicMock()

    app.dependency_overrides[get_session_service] = lambda: service

    try:
        response = client.put(
            "/api/v1/sessions/1",
            json={"session_type": "RACE", "weather": "dry"},
        )

        assert response.status_code == 422
        service.update_session.assert_not_called()
    finally:
        app.dependency_overrides.clear()


# --------------------------------------------------------------------------
# PUT /laps/{lap_id}
# --------------------------------------------------------------------------


def test_put_lap_forwards_provided_fields():
    service = MagicMock()
    service.update_lap.return_value = make_lap(lap_time_seconds=88.5)

    app.dependency_overrides[get_lap_service] = lambda: service

    try:
        response = client.put(
            "/api/v1/laps/1",
            json={
                "lap_time_seconds": 88.5,
                "sector_1_time_seconds": 29.5,
                "sector_2_time_seconds": 30.5,
                "sector_3_time_seconds": 28.5,
            },
        )

        assert response.status_code == 200

        service.update_lap.assert_called_once_with(
            lap_id=1,
            lap_time_seconds=88.5,
            sector_1_time_seconds=29.5,
            sector_2_time_seconds=30.5,
            sector_3_time_seconds=28.5,
            fields_set={
                "lap_time_seconds",
                "sector_1_time_seconds",
                "sector_2_time_seconds",
                "sector_3_time_seconds",
            },
        )
    finally:
        app.dependency_overrides.clear()


def test_put_lap_forwards_explicit_null_sector_for_clearing():
    service = MagicMock()
    service.update_lap.return_value = make_lap(sector_1_time_seconds=None)

    app.dependency_overrides[get_lap_service] = lambda: service

    try:
        response = client.put(
            "/api/v1/laps/1",
            json={"sector_1_time_seconds": None},
        )

        assert response.status_code == 200
        assert response.json()["sector_1_time_seconds"] is None

        service.update_lap.assert_called_once_with(
            lap_id=1,
            lap_time_seconds=None,
            sector_1_time_seconds=None,
            sector_2_time_seconds=None,
            sector_3_time_seconds=None,
            fields_set={"sector_1_time_seconds"},
        )
    finally:
        app.dependency_overrides.clear()


def test_put_lap_forwards_presence_for_omitted_sectors():
    service = MagicMock()
    service.update_lap.return_value = make_lap(lap_time_seconds=88.5)

    app.dependency_overrides[get_lap_service] = lambda: service

    try:
        response = client.put(
            "/api/v1/laps/1",
            json={"lap_time_seconds": 88.5},
        )

        assert response.status_code == 200

        service.update_lap.assert_called_once_with(
            lap_id=1,
            lap_time_seconds=88.5,
            sector_1_time_seconds=None,
            sector_2_time_seconds=None,
            sector_3_time_seconds=None,
            fields_set={"lap_time_seconds"},
        )
    finally:
        app.dependency_overrides.clear()


def test_put_lap_rejects_explicit_null_lap_time():
    service = MagicMock()

    app.dependency_overrides[get_lap_service] = lambda: service

    try:
        response = client.put(
            "/api/v1/laps/1",
            json={"lap_time_seconds": None},
        )

        assert response.status_code == 422
        service.update_lap.assert_not_called()
    finally:
        app.dependency_overrides.clear()


def test_put_lap_returns_404_when_missing():
    service = MagicMock()
    service.update_lap.return_value = None

    app.dependency_overrides[get_lap_service] = lambda: service

    try:
        response = client.put(
            "/api/v1/laps/999",
            json={"lap_time_seconds": 90.0},
        )

        assert response.status_code == 404
        assert response.json()["detail"] == "Lap 999 not found"
    finally:
        app.dependency_overrides.clear()


def test_put_lap_rejects_empty_payload():
    service = MagicMock()

    app.dependency_overrides[get_lap_service] = lambda: service

    try:
        response = client.put("/api/v1/laps/1", json={})

        assert response.status_code == 422
        service.update_lap.assert_not_called()
    finally:
        app.dependency_overrides.clear()


def test_put_lap_rejects_unknown_field():
    service = MagicMock()

    app.dependency_overrides[get_lap_service] = lambda: service

    try:
        response = client.put(
            "/api/v1/laps/1",
            json={"lap_time_seconds": 90.0, "tyre_compound": "SOFT"},
        )

        assert response.status_code == 422
        service.update_lap.assert_not_called()
    finally:
        app.dependency_overrides.clear()


def test_get_lap_serializes_null_sectors():
    service = MagicMock()
    service.get_lap.return_value = make_lap(
        sector_1_time_seconds=None,
        sector_3_time_seconds=None,
    )

    app.dependency_overrides[get_lap_service] = lambda: service

    try:
        response = client.get("/api/v1/laps/1")

        assert response.status_code == 200
        body = response.json()
        assert body["sector_1_time_seconds"] is None
        assert body["sector_2_time_seconds"] == 31.0
        assert body["sector_3_time_seconds"] is None
        assert body["lap_time_seconds"] == 90.0
    finally:
        app.dependency_overrides.clear()


def test_put_lap_serializes_null_sectors():
    service = MagicMock()
    service.update_lap.return_value = make_lap(sector_2_time_seconds=None)

    app.dependency_overrides[get_lap_service] = lambda: service

    try:
        response = client.put(
            "/api/v1/laps/1",
            json={"sector_2_time_seconds": None},
        )

        assert response.status_code == 200
        assert response.json()["sector_2_time_seconds"] is None
    finally:
        app.dependency_overrides.clear()


# --------------------------------------------------------------------------
# PUT /races/{race_id}
# --------------------------------------------------------------------------


def test_put_race_forwards_provided_fields():
    service = MagicMock()
    service.update_race.return_value = make_race(
        name="British Grand Prix",
        season=2025,
        round_number=11,
    )

    app.dependency_overrides[get_race_service] = lambda: service

    try:
        response = client.put(
            "/api/v1/races/1",
            json={
                "name": "British Grand Prix",
                "season": 2025,
                "round_number": 11,
            },
        )

        assert response.status_code == 200

        service.update_race.assert_called_once_with(
            race_id=1,
            name="British Grand Prix",
            season=2025,
            round_number=11,
            fields_set={"name", "season", "round_number"},
        )
    finally:
        app.dependency_overrides.clear()


def test_put_race_returns_404_when_missing():
    service = MagicMock()
    service.update_race.return_value = None

    app.dependency_overrides[get_race_service] = lambda: service

    try:
        response = client.put("/api/v1/races/999", json={"name": "Nobody"})

        assert response.status_code == 404
        assert response.json()["detail"] == "Race 999 not found"
    finally:
        app.dependency_overrides.clear()


def test_put_race_rejects_empty_payload():
    service = MagicMock()

    app.dependency_overrides[get_race_service] = lambda: service

    try:
        response = client.put("/api/v1/races/1", json={})

        assert response.status_code == 422
        service.update_race.assert_not_called()
    finally:
        app.dependency_overrides.clear()


def test_put_race_rejects_unknown_field():
    service = MagicMock()

    app.dependency_overrides[get_race_service] = lambda: service

    try:
        response = client.put(
            "/api/v1/races/1",
            json={"name": "British Grand Prix", "circuit": "Silverstone"},
        )

        assert response.status_code == 422
        service.update_race.assert_not_called()
    finally:
        app.dependency_overrides.clear()
