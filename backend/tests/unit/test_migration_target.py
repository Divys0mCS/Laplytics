"""Unit tests for Alembic migration-target validation.

The validator is exercised directly; no Alembic migration runs and no
database is contacted.
"""

from types import SimpleNamespace

import pytest

from app.config.integration_safety import (
    IntegrationSafetyError,
    validate_migration_target,
)
from app.config.settings import settings

SECRET = "supersecret"
DEV_URL = f"postgresql+pg8000://user:{SECRET}@localhost:5432/racepulse"
TEST_URL = (
    f"postgresql+pg8000://user:{SECRET}@localhost:5432/racepulse_test"
)


@pytest.fixture
def test_configuration(monkeypatch):
    monkeypatch.setattr(settings, "environment", "test")
    monkeypatch.setattr(settings, "database_url", DEV_URL)
    monkeypatch.setattr(settings, "test_database_url", TEST_URL)
    # Ordinary migrations must not require the destructive-test opt-ins.
    monkeypatch.setattr(settings, "run_integration_tests", False)
    monkeypatch.setattr(settings, "allow_test_db_reset", False)
    monkeypatch.setattr(settings, "test_database_allowlist", "")
    return settings


def test_migration_accepts_valid_local_test_target(test_configuration):
    target = validate_migration_target()

    assert target is not None
    assert target.endpoint == ("localhost", 5432, "racepulse_test")


def test_migration_refuses_test_target_equal_to_database_url(
    test_configuration, monkeypatch
):
    monkeypatch.setattr(test_configuration, "database_url", TEST_URL)

    with pytest.raises(
        IntegrationSafetyError, match="is the DATABASE_URL database"
    ):
        validate_migration_target()


def test_migration_refuses_same_database_name_on_alias_host(
    test_configuration, monkeypatch
):
    monkeypatch.setattr(
        test_configuration,
        "database_url",
        f"postgresql+pg8000://user:{SECRET}@db:5432/racepulse_test",
    )

    with pytest.raises(
        IntegrationSafetyError, match="names the same database as DATABASE_URL"
    ):
        validate_migration_target()


def test_migration_refuses_test_target_equal_to_database_url_with_default_port(
    test_configuration, monkeypatch
):
    monkeypatch.setattr(
        test_configuration,
        "database_url",
        f"postgresql+pg8000://user:{SECRET}@localhost/racepulse_test",
    )

    with pytest.raises(
        IntegrationSafetyError, match="is the DATABASE_URL database"
    ):
        validate_migration_target()


def test_migration_requires_test_database_url(test_configuration, monkeypatch):
    monkeypatch.setattr(test_configuration, "test_database_url", None)

    with pytest.raises(IntegrationSafetyError) as raised:
        validate_migration_target()

    message = str(raised.value)
    assert "TEST_DATABASE_URL" in message
    assert SECRET not in message


def test_migration_refuses_remote_test_suffix_without_allowlist(
    test_configuration, monkeypatch
):
    monkeypatch.setattr(
        test_configuration,
        "test_database_url",
        f"postgresql+pg8000://user:{SECRET}"
        "@ep-example.neon.tech:5432/racepulse_test",
    )

    with pytest.raises(
        IntegrationSafetyError, match="not a trusted test database"
    ):
        validate_migration_target()


def test_migration_accepts_exact_allowlisted_endpoint(
    test_configuration, monkeypatch
):
    monkeypatch.setattr(
        test_configuration,
        "test_database_url",
        f"postgresql+pg8000://user:{SECRET}"
        "@ep-example.neon.tech:5432/analytics",
    )
    monkeypatch.setattr(
        test_configuration,
        "test_database_allowlist",
        "postgresql://ep-example.neon.tech:5432/analytics",
    )

    target = validate_migration_target()

    assert target is not None
    assert target.identity == (
        "postgresql",
        "ep-example.neon.tech",
        5432,
        "analytics",
    )


def test_migration_returns_none_in_development(
    test_configuration, monkeypatch
):
    monkeypatch.setattr(test_configuration, "environment", "development")

    assert validate_migration_target() is None


def test_migration_returns_none_in_production(
    test_configuration, monkeypatch
):
    monkeypatch.setattr(test_configuration, "environment", "production")

    assert validate_migration_target() is None


def test_migration_refuses_an_unknown_environment(monkeypatch):
    # Bypass the Settings validator to prove the safety layer itself fails
    # closed if it ever receives an unvalidated environment value.
    import app.config.integration_safety as safety

    monkeypatch.setattr(
        safety,
        "settings",
        SimpleNamespace(
            environment="testt",
            database_url=DEV_URL,
            test_database_url=TEST_URL,
            run_integration_tests=False,
            allow_test_db_reset=False,
            test_database_allowlist="",
        ),
    )

    with pytest.raises(
        IntegrationSafetyError, match="ENVIRONMENT is not valid"
    ):
        safety.validate_migration_target()
