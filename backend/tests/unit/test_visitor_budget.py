from fastapi.testclient import TestClient

from app.config.settings import settings
from app.main import app
from app.services.visitor_budget import VisitorBudget


def test_visitor_and_service_budgets_expire():
    now = [0]
    budget = VisitorBudget(lambda: now[0])
    for peer in ("a", "b", "c", "d"):
        assert [budget.admit(peer) for _ in range(60)] == [0] * 60
        assert budget.admit(peer) == 60
    assert budget.admit("e") == 60
    now[0] = 60
    assert budget.admit("e") == 0


def test_production_blocks_database_writes_even_if_read_only_setting_is_off(monkeypatch):
    monkeypatch.setattr(settings, "environment", "production")
    monkeypatch.setattr(settings, "read_only_api", False)
    with TestClient(app) as client:
        assert client.post("/api/v1/laps", json={}).status_code == 403
