"""Unit tests for live PostgreSQL connection identity verification.

All connections are mocks. No driver or database is used.
"""

from unittest.mock import MagicMock

import pytest

from app.config.integration_safety import (
    IntegrationDatabase,
    IntegrationSafetyError,
    read_live_database_identity,
    verify_connection_identity,
)
from app.config.settings import settings

TARGET = IntegrationDatabase(
    backend="postgresql",
    host="localhost",
    port=5432,
    database="racepulse_test",
)
REMOTE_TARGET = IntegrationDatabase(
    backend="postgresql",
    host="ep-example.neon.tech",
    port=5432,
    database="analytics_test",
)


@pytest.fixture(autouse=True)
def configured_primary(monkeypatch):
    monkeypatch.setattr(
        settings,
        "database_url",
        "postgresql+pg8000://user:secret@localhost:5432/racepulse",
    )


def make_connection(row=("racepulse_test", "127.0.0.1", 5432), dialect="postgresql"):
    connection = MagicMock()
    connection.dialect.name = dialect
    connection.execute.return_value.one.return_value = row
    return connection


def test_read_live_identity_returns_all_properties():
    identity = read_live_database_identity(make_connection())

    assert identity.database == "racepulse_test"
    assert identity.server_address == "127.0.0.1"
    assert identity.server_port == 5432


def test_live_identity_matches_the_validated_database():
    live = verify_connection_identity(make_connection(), TARGET)

    assert live.database == "racepulse_test"


def test_live_database_mismatch_is_refused():
    with pytest.raises(
        IntegrationSafetyError, match="does not match the validated"
    ):
        verify_connection_identity(
            make_connection(("other_database", "127.0.0.1", 5432)),
            TARGET,
        )


def test_live_connection_to_primary_database_is_refused():
    primary_target = IntegrationDatabase(
        backend="postgresql",
        host="localhost",
        port=5432,
        database="racepulse",
    )

    with pytest.raises(
        IntegrationSafetyError, match="is the DATABASE_URL database"
    ):
        verify_connection_identity(
            make_connection(("racepulse", "127.0.0.1", 5432)),
            primary_target,
        )


def test_missing_server_address_is_refused_for_network_target():
    with pytest.raises(
        IntegrationSafetyError, match="server identity could not be established"
    ):
        verify_connection_identity(
            make_connection(("racepulse_test", None, 5432)),
            TARGET,
        )


def test_missing_server_port_is_refused_for_network_target():
    with pytest.raises(
        IntegrationSafetyError, match="server port could not be established"
    ):
        verify_connection_identity(
            make_connection(("racepulse_test", "127.0.0.1", None)),
            TARGET,
        )


def test_local_server_port_mismatch_is_refused():
    with pytest.raises(
        IntegrationSafetyError, match="does not match the validated"
    ):
        verify_connection_identity(
            make_connection(("racepulse_test", "127.0.0.1", 5433)),
            TARGET,
        )


def test_identity_query_failure_is_refused_without_leaking_details():
    connection = make_connection()
    connection.execute.side_effect = RuntimeError("password=supersecret")

    with pytest.raises(IntegrationSafetyError) as raised:
        read_live_database_identity(connection)

    assert "supersecret" not in str(raised.value)


def test_non_postgresql_connection_is_refused():
    with pytest.raises(
        IntegrationSafetyError, match="only implemented for PostgreSQL"
    ):
        verify_connection_identity(
            make_connection(("racepulse_test", None, None), dialect="sqlite"),
            TARGET,
        )


def test_remote_proxy_port_is_inspected_but_not_treated_as_proof():
    # A pooler/proxy may report its own backend port. The authoritative check
    # remains current_database(); the address and port are still inspected.
    live = verify_connection_identity(
        make_connection(("analytics_test", "10.0.0.7", 6432)),
        REMOTE_TARGET,
    )

    assert live.server_address == "10.0.0.7"
    assert live.server_port == 6432


def test_remote_target_requires_a_server_address():
    with pytest.raises(
        IntegrationSafetyError, match="server identity could not be established"
    ):
        verify_connection_identity(
            make_connection(("analytics_test", None, 5432)),
            REMOTE_TARGET,
        )
