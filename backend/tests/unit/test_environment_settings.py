"""Unit tests for strict ENVIRONMENT validation.

No database is contacted. Settings instances are constructed explicitly so
the process-wide .env file cannot make these assertions environment-dependent.
"""

from pathlib import Path

import pytest
from pydantic import ValidationError

from app.config.settings import ALLOWED_ENVIRONMENTS, Settings

BASE = {
    "database_url": "postgresql+pg8000://user:secret@localhost:5432/racepulse",
    "secret_key": "test-secret-key",
}
ENV_FILE = Path(__file__).resolve().parents[1] / "fixtures" / "settings.env.example"


def load(**overrides):
    return Settings(_env_file=None, **BASE, **overrides)


def test_allowed_environment_set_is_explicit():
    assert ALLOWED_ENVIRONMENTS == {"development", "test", "production"}


@pytest.mark.parametrize("value", ["test", "TEST", "Test", "  test  "])
def test_environment_is_normalised(value):
    assert load(environment=value).environment == "test"


@pytest.mark.parametrize("value", ["testt", "testing", "prod", "", "   "])
def test_unknown_or_empty_environment_is_rejected(value):
    with pytest.raises(ValidationError, match="ENVIRONMENT must be one of"):
        load(environment=value)


def test_missing_environment_defaults_to_development(monkeypatch):
    monkeypatch.delenv("ENVIRONMENT", raising=False)

    assert load().environment == "development"


def test_empty_environment_variable_is_rejected(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "")

    with pytest.raises(ValidationError, match="ENVIRONMENT must be one of"):
        load()


def test_whitespace_environment_variable_is_rejected(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "   ")

    with pytest.raises(ValidationError, match="ENVIRONMENT must be one of"):
        load()


def test_shell_environment_wins_over_dotenv(monkeypatch):
    for name in (
        "DATABASE_URL",
        "TEST_DATABASE_URL",
        "SECRET_KEY",
        "ENVIRONMENT",
        "RUN_INTEGRATION_TESTS",
        "ALLOW_TEST_DB_RESET",
        "TEST_DATABASE_ALLOWLIST",
    ):
        monkeypatch.delenv(name, raising=False)

    monkeypatch.setenv("ENVIRONMENT", "production")

    loaded = Settings(_env_file=ENV_FILE)

    assert loaded.environment == "production"


def test_dotenv_environment_is_used_when_shell_is_unset(monkeypatch):
    monkeypatch.delenv("ENVIRONMENT", raising=False)

    loaded = Settings(_env_file=ENV_FILE)

    assert loaded.environment == "development"


def test_assignment_is_validated_and_normalised():
    loaded = load()

    loaded.environment = "TEST"
    assert loaded.environment == "test"

    with pytest.raises(ValidationError, match="ENVIRONMENT must be one of"):
        loaded.environment = "testt"
