"""Test configuration for the RacePulse backend.

Unit tests never connect to a database.

Integration tests are opt-in and destructive: they TRUNCATE every application
table in the configured test database before each test. They are skipped
unless all of the following are true:

* ``ENVIRONMENT=test``
* ``TEST_DATABASE_URL`` is configured
* ``RUN_INTEGRATION_TESTS`` is enabled
* ``--run-integration`` appears on the actual pytest command line

``PYTEST_ADDOPTS`` and the ``addopts`` ini value do not count as the explicit
command-line opt-in. Immediately before cleanup,
``validate_integration_database`` additionally requires
``ALLOW_TEST_DB_RESET`` and re-validates the target. Cleanup is PostgreSQL-only:
the exact connection that will execute TRUNCATE must prove
``current_database()``, and its server address/port are inspected before any
destructive SQL runs.
"""

import pytest
from sqlalchemy import text

from app.config.integration_safety import (
    ensure_engine_points_at,
    ensure_single_process,
    integration_cli_opt_in,
    integration_requested,
    validate_integration_database,
    verify_connection_identity,
)
from app.config.settings import settings
from app.database import models as _models  # noqa: F401  (registers tables)
from app.database.base import Base
from app.database.connection import engine


def pytest_addoption(parser):
    parser.addoption(
        "--run-integration",
        action="store_true",
        default=False,
        help=(
            "run destructive integration tests against the validated test "
            "database (also requires ENVIRONMENT=test, TEST_DATABASE_URL, "
            "RUN_INTEGRATION_TESTS=1 and ALLOW_TEST_DB_RESET=true)"
        ),
    )


def _integration_selected(config) -> bool:
    """Require the flag on the real pytest command line, not PYTEST_ADDOPTS."""

    return integration_cli_opt_in(config.invocation_params.args)


def _skip_reason(config) -> str:
    if not _integration_selected(config) and integration_requested():
        return "pass --run-integration to run destructive integration tests"

    if settings.environment != "test":
        return "integration tests require ENVIRONMENT=test"

    if not (settings.test_database_url or "").strip():
        return "integration tests require TEST_DATABASE_URL"

    if not settings.run_integration_tests:
        return "set RUN_INTEGRATION_TESTS=1 to enable integration tests"

    return "pass --run-integration to run destructive integration tests"


def pytest_configure(config):
    config.addinivalue_line(
        "markers",
        "integration: destructive tests that reset a dedicated test database",
    )


def pytest_collection_modifyitems(config, items):
    for item in items:
        path = str(item.path).replace("\\", "/")
        if "/tests/integration/" in path:
            item.add_marker(pytest.mark.integration)

    if integration_requested() and _integration_selected(config):
        return

    skip = pytest.mark.skip(reason=_skip_reason(config))
    for item in items:
        if item.get_closest_marker("integration"):
            item.add_marker(skip)


def _clear_integration_database(target) -> None:
    """Verify the live connection, then reset the validated test database.

    The identity query and TRUNCATE execute on the same connection inside the
    same transaction. No destructive SQL runs until identity verification
    succeeds; any failure rolls the transaction back.
    """

    with engine.begin() as connection:
        verify_connection_identity(connection, target)

        table_names = ", ".join(
            table.name for table in reversed(Base.metadata.sorted_tables)
        )
        connection.execute(
            text(
                f"TRUNCATE TABLE {table_names} "
                "RESTART IDENTITY CASCADE"
            )
        )


def _assert_engine_points_at(target) -> None:
    ensure_engine_points_at(engine.url, target)


@pytest.fixture(autouse=True)
def clean_integration_database(request):
    """Reset the validated test database; never runs for unit tests."""

    if not request.node.get_closest_marker("integration"):
        yield
        return

    ensure_single_process(request.config)
    target = validate_integration_database()
    _assert_engine_points_at(target)
    _clear_integration_database(target)
    yield
