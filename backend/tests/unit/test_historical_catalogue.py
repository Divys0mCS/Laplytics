from fastapi.testclient import TestClient

from app.api.routes import historical
from app.main import app


def test_online_catalogue_compares_two_teams_without_database(monkeypatch):
    session = {"session_key": 9554, "session_name": "Qualifying",
               "circuit_short_name": "Silverstone", "date_start": "2024-07-06T14:00:00Z",
               "date_end": "2024-07-06T15:10:00Z"}

    def provider(endpoint, **params):
        if endpoint == "sessions":
            return [session]
        if endpoint == "drivers":
            return [{"driver_number": 1, "full_name": "Driver A", "team_name": "Team A", "team_colour": "123abc"},
                    {"driver_number": 4, "full_name": "Driver B", "team_name": "Team B"}]
        if endpoint == "laps":
            return [{"lap_number": 20, "lap_duration": 86.35,
                     "date_start": session["date_start"]},
                    {"lap_number": 21, "lap_duration": None}]
        assert endpoint == "car_data"
        return [{"date": f"2024-07-06T14:00:0{i}Z", "speed": 250, "brake": 0}
                for i in (1, 2)]

    monkeypatch.setattr(historical, "rows", provider)
    with TestClient(app) as client:
        base = "/api/v1/historical/sessions"
        assert client.get(base, params={"year": 2024}).json()[0]["session_key"] == 9554
        assert [driver["team_name"] for driver in client.get(f"{base}/9554/drivers").json()] == [
            "Team A", "Team B"
        ]
        assert client.get(f"{base}/9554/drivers").json()[0]["team_colour"] == "123abc"
        assert client.get(f"{base}/9554/drivers").json()[1]["team_colour"] is None
        for driver in (1, 4):
            url = f"{base}/9554/drivers/{driver}/laps"
            assert [lap["lap_number"] for lap in client.get(url).json()] == [20]
            response = client.get(f"{url}/20")
            assert response.status_code == 200
            assert response.json()["lap_id"] == f"openf1-9554-{driver}-20"
            assert len(response.json()["samples"]) == 2
            assert client.get(f"{url}/21").status_code == 422


def test_production_requires_explicit_enablement(monkeypatch):
    monkeypatch.setattr(historical.settings, "environment", "production")
    monkeypatch.setattr(historical.settings, "enable_public_openf1", False)
    with TestClient(app) as client:
        assert client.get("/api/v1/historical/sessions?year=2024").status_code == 503


def test_provider_rate_limit_is_reported(monkeypatch):
    import httpx

    request = httpx.Request("GET", "https://api.openf1.org/v1/sessions")
    response = httpx.Response(429, request=request)

    def rate_limited(*args):
        raise httpx.HTTPStatusError("Too many requests", request=request, response=response)

    monkeypatch.setattr(historical.gateway, "get", rate_limited)
    with TestClient(app) as client:
        result = client.get("/api/v1/historical/sessions?year=2024")
        assert result.status_code == 503
        assert "rate limit" in result.json()["detail"]
