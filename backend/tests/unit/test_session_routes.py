from unittest.mock import MagicMock

from fastapi.testclient import TestClient

from app.api.dependencies import get_session_service
from app.database.models.session import SessionModel
from app.main import app


def make_session() -> SessionModel:
    return SessionModel(
        session_id=1,
        race_id=1,
        session_type="RACE",
    )


def test_create_session():
    service = MagicMock()
    service.create_session.return_value = make_session()

    app.dependency_overrides[get_session_service] = lambda: service

    try:
        client = TestClient(app)

        response = client.post("/api/v1/sessions", json={
            "race_id": 1,
            "session_type": "RACE",
        })

        assert response.status_code == 201
        assert response.json() == {
            "session_id": 1,
            "race_id": 1,
            "session_type": "RACE",
        }

        service.create_session.assert_called_once_with(
            race_id=1,
            session_type="RACE",
        )

    finally:
        app.dependency_overrides.clear()


def test_get_session():
    service = MagicMock()
    service.get_session.return_value = make_session()

    app.dependency_overrides[get_session_service] = lambda: service

    try:
        client = TestClient(app)

        response = client.get("/api/v1/sessions/1")

        assert response.status_code == 200
        assert response.json()["session_id"] == 1

        service.get_session.assert_called_once_with(1)

    finally:
        app.dependency_overrides.clear()


def test_get_session_returns_404_when_not_found():
    service = MagicMock()
    service.get_session.return_value = None

    app.dependency_overrides[get_session_service] = lambda: service

    try:
        client = TestClient(app)

        response = client.get("/api/v1/sessions/999")

        assert response.status_code == 404
        assert response.json()["detail"] == "Session 999 not found"

    finally:
        app.dependency_overrides.clear()


def test_list_sessions():
    service = MagicMock()
    service.list_sessions.return_value = [make_session()]

    app.dependency_overrides[get_session_service] = lambda: service

    try:
        client = TestClient(app)

        response = client.get("/api/v1/sessions")

        assert response.status_code == 200
        assert len(response.json()) == 1
        assert response.json()[0]["session_id"] == 1

        service.list_sessions.assert_called_once_with(
            skip=0,
            limit=20,
        )

    finally:
        app.dependency_overrides.clear()


def test_list_sessions_accepts_pagination():
    service = MagicMock()
    service.list_sessions.return_value = [make_session()]

    app.dependency_overrides[get_session_service] = lambda: service

    try:
        client = TestClient(app)

        response = client.get("/api/v1/sessions?skip=20&limit=10")

        assert response.status_code == 200
        assert len(response.json()) == 1

        service.list_sessions.assert_called_once_with(
            skip=20,
            limit=10,
        )

    finally:
        app.dependency_overrides.clear()


def test_list_sessions_rejects_negative_skip():
    service = MagicMock()

    app.dependency_overrides[get_session_service] = lambda: service

    try:
        client = TestClient(app)

        response = client.get("/api/v1/sessions?skip=-1")

        assert response.status_code == 422
        service.list_sessions.assert_not_called()

    finally:
        app.dependency_overrides.clear()


def test_list_sessions_rejects_invalid_limit():
    service = MagicMock()

    app.dependency_overrides[get_session_service] = lambda: service

    try:
        client = TestClient(app)

        response = client.get("/api/v1/sessions?limit=101")

        assert response.status_code == 422
        service.list_sessions.assert_not_called()

    finally:
        app.dependency_overrides.clear()


def test_delete_session():
    service = MagicMock()
    service.delete_session.return_value = True

    app.dependency_overrides[get_session_service] = lambda: service

    try:
        client = TestClient(app)

        response = client.delete("/api/v1/sessions/1")

        assert response.status_code == 204
        service.delete_session.assert_called_once_with(1)

    finally:
        app.dependency_overrides.clear()


def test_delete_session_returns_404_when_not_found():
    service = MagicMock()
    service.delete_session.return_value = False

    app.dependency_overrides[get_session_service] = lambda: service

    try:
        client = TestClient(app)

        response = client.delete("/api/v1/sessions/999")

        assert response.status_code == 404
        assert response.json()["detail"] == "Session 999 not found"

    finally:
        app.dependency_overrides.clear()


def test_delete_session_rejects_non_positive_id():
    service = MagicMock()

    app.dependency_overrides[get_session_service] = lambda: service

    try:
        client = TestClient(app)

        response = client.delete("/api/v1/sessions/0")

        assert response.status_code == 422
        service.delete_session.assert_not_called()

    finally:
        app.dependency_overrides.clear()


def test_get_session_by_race_and_type():
    service = MagicMock()
    # Return a LIST, not a single session
    service.get_session_by_race_and_type.return_value = [make_session()]

    app.dependency_overrides[get_session_service] = lambda: service

    try:
        client = TestClient(app)

        response = client.get("/api/v1/sessions/race/1/RACE")

        assert response.status_code == 200
        assert len(response.json()) == 1
        assert response.json()[0]["session_id"] == 1

        service.get_session_by_race_and_type.assert_called_once_with(
            race_id=1,
            session_type="RACE",
        )

    finally:
        app.dependency_overrides.clear()