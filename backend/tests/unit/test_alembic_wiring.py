"""Isolated wiring tests for backend/alembic/env.py.

A fake ``alembic`` module and fake SQLAlchemy engine are installed before the
environment script is executed. No real configuration URL is resolved, no
driver is loaded, and no migration SQL is executed.
"""

from contextlib import contextmanager
from pathlib import Path
import runpy
import sys
from types import ModuleType

import pytest
import sqlalchemy

import app.config.integration_safety as safety
import app.database.urls as urls
from app.config.integration_safety import (
    IntegrationDatabase,
    IntegrationSafetyError,
)

ENV_PATH = Path(__file__).resolve().parents[2] / "alembic" / "env.py"
MIGRATION_URL = "postgresql+pg8000://user:secret@localhost:5432/racepulse_test"
TARGET = IntegrationDatabase(
    backend="postgresql",
    host="localhost",
    port=5432,
    database="racepulse_test",
)


class FakeConfig:
    config_file_name = None
    config_ini_section = "alembic"

    def __init__(self):
        self.set_calls = []

    def set_main_option(self, key, value):
        self.set_calls.append((key, value))

    def get_main_option(self, key):
        return MIGRATION_URL

    def get_section(self, name, default=None):
        return {}


class FakeConnection:
    def __init__(self, events):
        self.events = events

    def rollback(self):
        self.events.append("rollback")


class FakeConnectable:
    def __init__(self, connection):
        self.connection = connection

    def connect(self):
        @contextmanager
        def connection_manager():
            yield self.connection

        return connection_manager()


class FakeContext:
    def __init__(self, *, offline, config, events):
        self.offline = offline
        self.config = config
        self.events = events

    def is_offline_mode(self):
        return self.offline

    def configure(self, **kwargs):
        self.events.append("configure")

    def begin_transaction(self):
        @contextmanager
        def transaction():
            yield

        return transaction()

    def run_migrations(self):
        self.events.append("run")

    def get_main_option(self, key):
        return self.config.get_main_option(key)


def _execute_env(
    monkeypatch,
    *,
    offline,
    validate_factory=None,
    events=None,
):
    events = [] if events is None else events
    config = FakeConfig()
    context = FakeContext(offline=offline, config=config, events=events)
    fake_alembic = ModuleType("alembic")
    fake_alembic.context = context
    monkeypatch.setitem(sys.modules, "alembic", fake_alembic)

    def default_validate():
        events.append("validate")
        return TARGET

    validate = (
        validate_factory(events)
        if validate_factory is not None
        else default_validate
    )

    def fake_verify(connection, target):
        events.append("verify")

    monkeypatch.setattr(
        safety,
        "validate_migration_target",
        validate,
    )
    monkeypatch.setattr(safety, "verify_connection_identity", fake_verify)
    monkeypatch.setattr(
        urls,
        "resolve_database_url",
        lambda: MIGRATION_URL,
    )

    connection = FakeConnection(events)
    monkeypatch.setattr(
        sqlalchemy,
        "engine_from_config",
        lambda *args, **kwargs: FakeConnectable(connection),
    )

    runpy.run_path(str(ENV_PATH))

    return events


def test_offline_validation_happens_before_migration(monkeypatch):
    events = _execute_env(monkeypatch, offline=True)

    assert events.index("validate") < events.index("run")
    assert "verify" not in events


def test_online_validation_and_live_identity_happen_before_migration(monkeypatch):
    events = _execute_env(monkeypatch, offline=False)

    assert events.index("validate") < events.index("verify")
    assert events.index("verify") < events.index("run")
    assert events.index("rollback") < events.index("configure")


@pytest.mark.parametrize("offline", [True, False])
def test_invalid_target_prevents_migration_execution(monkeypatch, offline):
    events = []

    def invalid_target(_events):
        def validate():
            events.append("validate")
            raise IntegrationSafetyError("invalid migration target")

        return validate

    with pytest.raises(IntegrationSafetyError, match="invalid migration target"):
        _execute_env(
            monkeypatch,
            offline=offline,
            validate_factory=invalid_target,
            events=events,
        )

    assert "run" not in events


def test_missing_test_url_prevents_migration_execution(monkeypatch):
    events = []

    def missing_test_url(_events):
        def validate():
            events.append("validate")
            raise IntegrationSafetyError(
                "TEST_DATABASE_URL is not configured"
            )

        return validate

    with pytest.raises(
        IntegrationSafetyError, match="TEST_DATABASE_URL is not configured"
    ):
        _execute_env(
            monkeypatch,
            offline=False,
            validate_factory=missing_test_url,
            events=events,
        )

    assert "run" not in events
