"""Integration test for the session-conflict path added in ISS-012.

Runs against the configured test database (skipped unless
``ENVIRONMENT=test`` and ``TEST_DATABASE_URL`` are set). It exercises the real
pg8000/psycopg constraint mapping rather than a mocked IntegrityError.
"""

from fastapi.testclient import TestClient

from app.main import app


def create_track(client: TestClient) -> int:
    response = client.post(
        "/api/v1/tracks",
        json={
            "name": "Conflict Test Circuit",
            "country": "Testland",
            "length_km": 4.5,
            "number_of_corners": 12,
        },
    )
    assert response.status_code == 201
    return response.json()["track_id"]


def create_race(client: TestClient, track_id: int) -> int:
    response = client.post(
        "/api/v1/races",
        json={
            "name": "Conflict Test Grand Prix",
            "season": 2024,
            "round_number": 1,
            "track_id": track_id,
            "race_date": "2024-01-01",
        },
    )
    assert response.status_code == 201
    return response.json()["race_id"]


def create_session(client: TestClient, race_id: int, session_type: str) -> int:
    response = client.post(
        "/api/v1/sessions",
        json={"race_id": race_id, "session_type": session_type},
    )
    assert response.status_code == 201
    return response.json()["session_id"]


def test_put_session_duplicate_type_returns_409_against_real_database():
    client = TestClient(app)

    race_id = create_race(client, create_track(client))
    race_session = create_session(client, race_id, "RACE")
    create_session(client, race_id, "QUALIFYING")

    conflict = client.put(
        f"/api/v1/sessions/{race_session}",
        json={"session_type": "QUALIFYING"},
    )

    assert conflict.status_code == 409
    assert "already exists" in conflict.json()["detail"]

    unchanged = client.get(f"/api/v1/sessions/{race_session}")
    assert unchanged.status_code == 200
    assert unchanged.json()["session_type"] == "RACE"

    reusable = client.put(
        f"/api/v1/sessions/{race_session}",
        json={"session_type": "SPRINT"},
    )
    assert reusable.status_code == 200
    assert reusable.json()["session_type"] == "SPRINT"
