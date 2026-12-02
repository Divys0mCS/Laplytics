"""Unit tests for the shared database URL resolver (no database access)."""

from pathlib import Path
from types import SimpleNamespace

import pytest

from app.config.settings import Settings, settings
from app.database import urls as urls_module
from app.database.urls import resolve_database_url

ENV_FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "settings.env.example"

SECRET = "supersecret"
DATABASE_URL = f"postgresql+pg8000://user:{SECRET}@db.internal:5432/racepulse"
TEST_DATABASE_URL = (
    f"postgresql+pg8000://user:{SECRET}@db.internal:5432/racepulse_test"
)


@pytest.fixture
def configured(monkeypatch):
    monkeypatch.setattr(settings, "environment", "test")
    monkeypatch.setattr(settings, "database_url", DATABASE_URL)
    monkeypatch.setattr(settings, "test_database_url", TEST_DATABASE_URL)
    return settings


def test_test_environment_prefers_test_database_url(configured):
    assert resolve_database_url() == TEST_DATABASE_URL


def test_development_environment_ignores_test_database_url(
    configured, monkeypatch
):
    monkeypatch.setattr(configured, "environment", "development")

    assert resolve_database_url() == DATABASE_URL


def test_production_environment_ignores_test_database_url(
    configured, monkeypatch
):
    monkeypatch.setattr(configured, "environment", "production")

    assert resolve_database_url() == DATABASE_URL


def test_missing_test_database_url_in_test_environment_raises(
    configured, monkeypatch
):
    monkeypatch.setattr(configured, "test_database_url", None)

    with pytest.raises(ValueError) as raised:
        resolve_database_url()

    message = str(raised.value)
    assert "TEST_DATABASE_URL is not configured" in message
    assert SECRET not in message


def test_blank_test_database_url_in_test_environment_raises(
    configured, monkeypatch
):
    monkeypatch.setattr(configured, "test_database_url", "   ")

    with pytest.raises(ValueError, match="TEST_DATABASE_URL"):
        resolve_database_url()


def test_missing_database_url_raises_without_leaking_credentials(
    configured, monkeypatch
):
    monkeypatch.setattr(configured, "environment", "development")
    monkeypatch.setattr(configured, "database_url", "")

    with pytest.raises(ValueError) as raised:
        resolve_database_url()

    message = str(raised.value)
    assert "DATABASE_URL is not configured" in message
    assert SECRET not in message


def test_settings_reads_test_configuration_from_env_file(monkeypatch):
    for name in (
        "DATABASE_URL",
        "TEST_DATABASE_URL",
        "RUN_INTEGRATION_TESTS",
        "ALLOW_TEST_DB_RESET",
        "TEST_DATABASE_ALLOWLIST",
        "SECRET_KEY",
        "ENVIRONMENT",
    ):
        monkeypatch.delenv(name, raising=False)

    loaded = Settings(_env_file=ENV_FIXTURE)

    assert loaded.database_url.endswith("/racepulse")
    assert loaded.test_database_url.endswith("/racepulse_test")
    assert loaded.run_integration_tests is True
    assert loaded.allow_test_db_reset is True
    assert loaded.environment == "development"


def test_unknown_environment_fails_closed(monkeypatch):
    monkeypatch.setattr(
        urls_module,
        "settings",
        SimpleNamespace(
            environment="testt",
            database_url=DATABASE_URL,
            test_database_url=TEST_DATABASE_URL,
        ),
    )

    with pytest.raises(ValueError, match="ENVIRONMENT is not valid"):
        urls_module.resolve_database_url()


def test_mixed_case_environment_normalises_to_test(monkeypatch):
    loaded = Settings(
        _env_file=None,
        environment="TEST",
        database_url=DATABASE_URL,
        test_database_url=TEST_DATABASE_URL,
        secret_key="test-secret-key",
    )
    monkeypatch.setattr(urls_module, "settings", loaded)

    assert loaded.environment == "test"
    assert urls_module.resolve_database_url() == TEST_DATABASE_URL
