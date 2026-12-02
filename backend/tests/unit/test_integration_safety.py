"""Unit tests for the integration-database safety validator.

No database is contacted; the settings object is monkeypatched and every
failure path is checked for credential-free messages.
"""

from types import SimpleNamespace

import pytest

import app.config.integration_safety as safety
from app.config.integration_safety import (
    IntegrationSafetyError,
    endpoint_from_url,
    ensure_engine_points_at,
    ensure_single_process,
    integration_requested,
    is_trusted_test_database,
    validate_integration_database,
)
from app.config.settings import settings

SECRET = "supersecret"
DEV_URL = (
    f"postgresql+pg8000://user:{SECRET}@localhost:5432/racepulse"
)
TEST_URL = (
    f"postgresql+pg8000://user:{SECRET}@localhost:5432/racepulse_test"
)
REMOTE_TEST_URL = (
    f"postgresql+pg8000://user:{SECRET}@ep-example.neon.tech:5432/analytics"
)
REMOTE_ALLOWLIST = "postgresql://ep-example.neon.tech:5432/analytics"


@pytest.fixture
def safe_configuration(monkeypatch):
    monkeypatch.setattr(settings, "environment", "test")
    monkeypatch.setattr(settings, "database_url", DEV_URL)
    monkeypatch.setattr(settings, "test_database_url", TEST_URL)
    monkeypatch.setattr(settings, "run_integration_tests", True)
    monkeypatch.setattr(settings, "allow_test_db_reset", True)
    monkeypatch.setattr(settings, "test_database_allowlist", "")
    return settings


def set_allowlist(monkeypatch, *entries: str) -> None:
    monkeypatch.setattr(settings, "test_database_allowlist", ", ".join(entries))


def assert_safe_message(exc_info) -> None:
    message = str(exc_info.value)
    assert SECRET not in message
    assert "postgresql+pg8000" not in message


def test_valid_local_configuration_returns_target(safe_configuration):
    target = validate_integration_database()

    assert target.identity == (
        "postgresql",
        "localhost",
        5432,
        "racepulse_test",
    )
    assert target.endpoint == ("localhost", 5432, "racepulse_test")


def test_production_is_refused(safe_configuration, monkeypatch):
    monkeypatch.setattr(safe_configuration, "environment", "production")

    with pytest.raises(IntegrationSafetyError, match="production") as raised:
        validate_integration_database()

    assert_safe_message(raised)


def test_development_is_refused(safe_configuration, monkeypatch):
    monkeypatch.setattr(safe_configuration, "environment", "development")

    with pytest.raises(
        IntegrationSafetyError, match="requires ENVIRONMENT=test"
    ) as raised:
        validate_integration_database()

    assert_safe_message(raised)


def test_run_integration_flag_is_required(safe_configuration, monkeypatch):
    monkeypatch.setattr(safe_configuration, "run_integration_tests", False)

    with pytest.raises(
        IntegrationSafetyError, match="RUN_INTEGRATION_TESTS"
    ) as raised:
        validate_integration_database()

    assert_safe_message(raised)


def test_allow_reset_flag_is_required(safe_configuration, monkeypatch):
    monkeypatch.setattr(safe_configuration, "allow_test_db_reset", False)

    with pytest.raises(
        IntegrationSafetyError, match="ALLOW_TEST_DB_RESET"
    ) as raised:
        validate_integration_database()

    assert_safe_message(raised)


def test_missing_test_database_url_is_refused(
    safe_configuration, monkeypatch
):
    monkeypatch.setattr(safe_configuration, "test_database_url", None)

    with pytest.raises(
        IntegrationSafetyError, match="TEST_DATABASE_URL is not configured"
    ) as raised:
        validate_integration_database()

    assert_safe_message(raised)


def test_blank_test_database_url_is_refused(
    safe_configuration, monkeypatch
):
    monkeypatch.setattr(safe_configuration, "test_database_url", "   ")

    with pytest.raises(
        IntegrationSafetyError, match="TEST_DATABASE_URL is not configured"
    ):
        validate_integration_database()


def test_target_equal_to_database_url_is_refused(
    safe_configuration, monkeypatch
):
    monkeypatch.setattr(safe_configuration, "database_url", TEST_URL)

    with pytest.raises(
        IntegrationSafetyError, match="is the DATABASE_URL database"
    ) as raised:
        validate_integration_database()

    assert_safe_message(raised)


def test_same_database_name_on_alias_host_is_refused(
    safe_configuration, monkeypatch
):
    # Docker Compose service name "db" and published localhost port resolve to
    # the same server. Different host strings must not hide the same database.
    monkeypatch.setattr(
        safe_configuration,
        "database_url",
        f"postgresql+pg8000://user:{SECRET}@db:5432/racepulse_test",
    )

    with pytest.raises(
        IntegrationSafetyError, match="names the same database as DATABASE_URL"
    ) as raised:
        validate_integration_database()

    assert_safe_message(raised)


def test_implicit_and_explicit_default_ports_are_equal(safe_configuration):
    implicit = f"postgresql+pg8000://user:{SECRET}@localhost/racepulse_test"
    explicit = f"postgresql+pg8000://user:{SECRET}@localhost:5432/racepulse_test"

    assert endpoint_from_url(implicit) == endpoint_from_url(explicit)
    assert endpoint_from_url(implicit) == ("localhost", 5432, "racepulse_test")


def test_implicit_default_port_equality_is_refused(
    safe_configuration, monkeypatch
):
    # DATABASE_URL omits :5432 while TEST_DATABASE_URL spells it out. Both
    # identify the same database and must be refused.
    monkeypatch.setattr(
        safe_configuration,
        "database_url",
        f"postgresql+pg8000://user:{SECRET}@localhost/racepulse_test",
    )

    with pytest.raises(
        IntegrationSafetyError, match="is the DATABASE_URL database"
    ):
        validate_integration_database()


def test_database_name_outside_rule_and_allowlist_is_refused(
    safe_configuration, monkeypatch
):
    monkeypatch.setattr(
        safe_configuration,
        "test_database_url",
        f"postgresql+pg8000://user:{SECRET}@localhost:5432/racepulse_prod",
    )

    with pytest.raises(
        IntegrationSafetyError, match="not a trusted test database"
    ) as raised:
        validate_integration_database()

    assert_safe_message(raised)
    assert "racepulse_prod" in str(raised.value)


def test_remote_test_suffix_is_not_automatically_trusted(
    safe_configuration, monkeypatch
):
    monkeypatch.setattr(
        safe_configuration,
        "test_database_url",
        f"postgresql+pg8000://user:{SECRET}"
        "@ep-example.neon.tech:5432/racepulse_test",
    )

    with pytest.raises(
        IntegrationSafetyError, match="not a trusted test database"
    ):
        validate_integration_database()


def test_local_test_suffix_is_trusted(safe_configuration):
    target = validate_integration_database()

    assert target.database == "racepulse_test"


def test_local_suffix_is_case_sensitive(safe_configuration, monkeypatch):
    monkeypatch.setattr(
        safe_configuration,
        "test_database_url",
        f"postgresql+pg8000://user:{SECRET}@localhost:5432/RACEPULSE_TEST",
    )

    with pytest.raises(
        IntegrationSafetyError, match="not a trusted test database"
    ):
        validate_integration_database()


def test_exact_allowlisted_endpoint_is_trusted(
    safe_configuration, monkeypatch
):
    monkeypatch.setattr(safe_configuration, "test_database_url", REMOTE_TEST_URL)
    set_allowlist(monkeypatch, REMOTE_ALLOWLIST)

    target = validate_integration_database()

    assert target.identity == (
        "postgresql",
        "ep-example.neon.tech",
        5432,
        "analytics",
    )


def test_allowlisted_name_on_another_host_is_refused(
    safe_configuration, monkeypatch
):
    set_allowlist(monkeypatch, REMOTE_ALLOWLIST)
    monkeypatch.setattr(
        safe_configuration,
        "test_database_url",
        f"postgresql+pg8000://user:{SECRET}@other-host:5432/analytics",
    )

    with pytest.raises(
        IntegrationSafetyError, match="not a trusted test database"
    ) as raised:
        validate_integration_database()

    assert_safe_message(raised)


def test_allowlisted_name_on_another_port_is_refused(
    safe_configuration, monkeypatch
):
    set_allowlist(monkeypatch, REMOTE_ALLOWLIST)
    monkeypatch.setattr(
        safe_configuration,
        "test_database_url",
        f"postgresql+pg8000://user:{SECRET}@ep-example.neon.tech:5433/analytics",
    )

    with pytest.raises(
        IntegrationSafetyError, match="not a trusted test database"
    ):
        validate_integration_database()


def test_allowlisted_name_on_another_backend_is_refused(
    safe_configuration, monkeypatch
):
    set_allowlist(monkeypatch, REMOTE_ALLOWLIST)
    monkeypatch.setattr(
        safe_configuration,
        "test_database_url",
        "sqlite:////tmp/analytics",
    )

    with pytest.raises(
        IntegrationSafetyError, match="not a trusted test database"
    ):
        validate_integration_database()


def test_allowlist_database_name_case_is_exact(
    safe_configuration, monkeypatch
):
    set_allowlist(
        monkeypatch,
        "postgresql://ep-example.neon.tech:5432/Analytics",
    )
    monkeypatch.setattr(
        safe_configuration,
        "test_database_url",
        f"postgresql+pg8000://user:{SECRET}"
        "@ep-example.neon.tech:5432/analytics",
    )

    with pytest.raises(
        IntegrationSafetyError, match="not a trusted test database"
    ):
        validate_integration_database()

    monkeypatch.setattr(
        safe_configuration,
        "test_database_url",
        f"postgresql+pg8000://user:{SECRET}"
        "@ep-example.neon.tech:5432/Analytics",
    )

    target = validate_integration_database()
    assert target.database == "Analytics"


def test_name_only_allowlist_entry_is_rejected(
    safe_configuration, monkeypatch
):
    set_allowlist(monkeypatch, "analytics")
    monkeypatch.setattr(safe_configuration, "test_database_url", REMOTE_TEST_URL)

    with pytest.raises(
        IntegrationSafetyError, match="TEST_DATABASE_ALLOWLIST"
    ) as raised:
        validate_integration_database()

    assert_safe_message(raised)


def test_allowlist_entry_with_credentials_is_rejected(
    safe_configuration, monkeypatch
):
    set_allowlist(
        monkeypatch,
        "postgresql://user:secret@ep-example.neon.tech:5432/analytics",
    )
    monkeypatch.setattr(safe_configuration, "test_database_url", REMOTE_TEST_URL)

    with pytest.raises(
        IntegrationSafetyError, match="must not contain credentials"
    ):
        validate_integration_database()


def test_resolver_mismatch_is_refused(safe_configuration, monkeypatch):
    monkeypatch.setattr(
        safety,
        "resolve_database_url",
        lambda: f"postgresql+pg8000://user:{SECRET}@localhost:5432/other_test",
    )

    with pytest.raises(
        IntegrationSafetyError,
        match="resolved database URL is not TEST_DATABASE_URL",
    ) as raised:
        validate_integration_database()

    assert_safe_message(raised)


def test_invalid_test_database_url_is_refused(
    safe_configuration, monkeypatch
):
    monkeypatch.setattr(
        safe_configuration, "test_database_url", "not a database url"
    )

    with pytest.raises(
        IntegrationSafetyError, match="not a valid database URL"
    ) as raised:
        validate_integration_database()

    assert_safe_message(raised)


def test_missing_database_url_is_refused(safe_configuration, monkeypatch):
    monkeypatch.setattr(safe_configuration, "database_url", "")

    with pytest.raises(IntegrationSafetyError) as raised:
        validate_integration_database()

    assert_safe_message(raised)


@pytest.mark.parametrize(
    "environment, test_url, run_flag, expected",
    [
        ("test", TEST_URL, True, True),
        ("test", TEST_URL, False, False),
        ("test", None, True, False),
        ("development", TEST_URL, True, False),
        ("production", TEST_URL, True, False),
    ],
)
def test_integration_requested(
    environment, test_url, run_flag, expected, monkeypatch
):
    monkeypatch.setattr(settings, "environment", environment)
    monkeypatch.setattr(settings, "test_database_url", test_url)
    monkeypatch.setattr(settings, "run_integration_tests", run_flag)

    assert integration_requested() is expected


def test_worker_process_is_refused():
    with pytest.raises(IntegrationSafetyError, match="pytest-xdist"):
        ensure_single_process(SimpleNamespace(workerinput={}))


def test_single_process_configuration_is_allowed():
    ensure_single_process(SimpleNamespace())


def test_engine_target_must_match_the_validated_database(
    safe_configuration,
):
    target = validate_integration_database()

    ensure_engine_points_at(TEST_URL, target)

    with pytest.raises(
        IntegrationSafetyError, match="does not point at the validated"
    ) as raised:
        ensure_engine_points_at(DEV_URL, target)

    assert_safe_message(raised)


def test_engine_target_accepts_implicit_default_port(safe_configuration):
    target = validate_integration_database()

    ensure_engine_points_at(
        f"postgresql+pg8000://user:{SECRET}@localhost/racepulse_test",
        target,
    )


def test_endpoint_normalises_loopback_hosts():
    assert endpoint_from_url(
        f"postgresql+pg8000://user:{SECRET}@127.0.0.1:5432/racepulse_test"
    ) == ("localhost", 5432, "racepulse_test")


def test_endpoint_normalises_trailing_dot_and_mapped_ipv6_loopback():
    assert endpoint_from_url(
        f"postgresql+pg8000://user:{SECRET}@localhost.:5432/racepulse_test"
    ) == ("localhost", 5432, "racepulse_test")
    assert endpoint_from_url(
        f"postgresql+pg8000://user:{SECRET}"
        "@[::ffff:127.0.0.1]:5432/racepulse_test"
    ) == ("localhost", 5432, "racepulse_test")


def test_explicit_zero_port_is_rejected(safe_configuration, monkeypatch):
    monkeypatch.setattr(
        safe_configuration,
        "test_database_url",
        f"postgresql+pg8000://user:{SECRET}@localhost:0/racepulse_test",
    )

    with pytest.raises(
        IntegrationSafetyError, match="invalid port"
    ) as raised:
        validate_integration_database()

    assert_safe_message(raised)


def test_port_above_tcp_range_is_rejected(safe_configuration, monkeypatch):
    monkeypatch.setattr(
        safe_configuration,
        "test_database_url",
        f"postgresql+pg8000://user:{SECRET}@localhost:70000/racepulse_test",
    )

    with pytest.raises(
        IntegrationSafetyError, match="invalid port"
    ) as raised:
        validate_integration_database()

    assert_safe_message(raised)


def test_unsupported_backend_is_refused(safe_configuration, monkeypatch):
    monkeypatch.setattr(
        safe_configuration,
        "test_database_url",
        f"mysql+mysqlconnector://user:{SECRET}@localhost:3306/racepulse_test",
    )

    with pytest.raises(
        IntegrationSafetyError, match="unsupported database backend"
    ) as raised:
        validate_integration_database()

    assert_safe_message(raised)


def test_is_trusted_test_database_requires_local_or_exact_allowlist(
    safe_configuration, monkeypatch
):
    from app.config.integration_safety import IntegrationDatabase

    remote = IntegrationDatabase(
        backend="postgresql",
        host="ep-example.neon.tech",
        port=5432,
        database="racepulse_test",
    )

    assert is_trusted_test_database(remote) is False

    set_allowlist(
        monkeypatch,
        "postgresql://ep-example.neon.tech:5432/racepulse_test",
    )

    assert is_trusted_test_database(remote) is True


def test_unknown_environment_is_refused_by_the_safety_layer(monkeypatch):
    # Bypass the Settings validator to prove the cleanup layer itself does not
    # fall through to development behaviour for an unvalidated environment.
    monkeypatch.setattr(
        safety,
        "settings",
        SimpleNamespace(
            environment="testt",
            database_url=DEV_URL,
            test_database_url=TEST_URL,
            run_integration_tests=True,
            allow_test_db_reset=True,
            test_database_allowlist="",
        ),
    )

    with pytest.raises(
        IntegrationSafetyError, match="ENVIRONMENT is not valid"
    ):
        validate_integration_database()


def test_allowlist_identity_includes_the_backend(
    safe_configuration, monkeypatch
):
    from app.config.integration_safety import IntegrationDatabase

    set_allowlist(monkeypatch, REMOTE_ALLOWLIST)

    same_address_wrong_backend = IntegrationDatabase(
        backend="sqlite",
        host="ep-example.neon.tech",
        port=5432,
        database="analytics",
    )

    assert is_trusted_test_database(same_address_wrong_backend) is False
