"""Safety gates for destructive integration-test database cleanup and migrations.

Nothing in this module connects to a database. It only inspects configuration
and parses URLs; every failure raises ``IntegrationSafetyError`` with a
message that never contains credentials or a complete database URL.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import ArgumentError

from app.config.settings import ALLOWED_ENVIRONMENTS, settings
from app.database.urls import resolve_database_url

TEST_DATABASE_SUFFIXES = ("_test", "_tests", "-test", "-tests")
LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
DEFAULT_PORTS = {"postgresql": 5432, "sqlite": 0}
SUPPORTED_BACKENDS = frozenset(DEFAULT_PORTS)
MAX_PORT = 65535


class IntegrationSafetyError(RuntimeError):
    """Raised when destructive integration setup is not provably safe."""


@dataclass(frozen=True)
class IntegrationDatabase:
    """Credential-free identity of a database endpoint."""

    backend: str
    host: str
    port: int
    database: str

    @property
    def endpoint(self) -> tuple[str, int, str]:
        """The address of the database, ignoring the driver."""
        return (self.host, self.port, self.database)

    @property
    def identity(self) -> tuple[str, str, int, str]:
        """The full allowlist identity, including the backend/dialect."""
        return (self.backend, self.host, self.port, self.database)


def _normalise_host(host: str | None) -> str:
    normalised = (host or "").strip().lower().rstrip(".")

    # IPv4-mapped IPv6 addresses address the same loopback interface as IPv4.
    if normalised.startswith("::ffff:") and "." in normalised:
        normalised = normalised.removeprefix("::ffff:")

    return "localhost" if normalised in LOOPBACK_HOSTS else normalised


def _normalise_port(backend: str, raw_port: object) -> int:
    if backend not in SUPPORTED_BACKENDS:
        raise IntegrationSafetyError(
            "database URL uses an unsupported database backend"
        )

    if backend == "sqlite":
        if raw_port not in (None, 0):
            raise IntegrationSafetyError(
                "SQLite database URLs must not specify a port"
            )
        return 0

    if raw_port is None:
        return DEFAULT_PORTS[backend]

    try:
        port = int(raw_port)
    except (TypeError, ValueError):
        raise IntegrationSafetyError(
            "database URL has an invalid port"
        ) from None

    if port <= 0 or port > MAX_PORT:
        raise IntegrationSafetyError("database URL has an invalid port")

    return port


def _identity_from_parsed(
    parsed: URL,
    label: str,
) -> IntegrationDatabase:
    backend = parsed.get_backend_name()

    if backend not in SUPPORTED_BACKENDS:
        raise IntegrationSafetyError(
            f"{label} uses an unsupported database backend"
        )

    database = parsed.database or ""

    if not database.strip():
        raise IntegrationSafetyError(f"{label} does not name a database")

    host = _normalise_host(parsed.host)

    if backend == "sqlite" and host:
        raise IntegrationSafetyError(
            f"{label} is not a valid SQLite database URL"
        )

    return IntegrationDatabase(
        backend=backend,
        host=host,
        port=_normalise_port(backend, parsed.port),
        database=database,
    )


def endpoint_from_url(url: str | URL) -> tuple[str, int, str]:
    """Return ``(host, port, database)`` with default ports normalised."""

    if isinstance(url, URL):
        parsed = url
    else:
        try:
            parsed = make_url(url)
        except (ArgumentError, TypeError, ValueError):
            raise IntegrationSafetyError(
                "database URL is not valid"
            ) from None

    return _identity_from_parsed(parsed, "database URL").endpoint


def _parse_target(url: str, label: str) -> IntegrationDatabase:
    try:
        parsed = make_url(url)
    except (ArgumentError, TypeError, ValueError):
        raise IntegrationSafetyError(
            f"{label} is not a valid database URL"
        ) from None

    return _identity_from_parsed(parsed, label)


def _parse_allowlist_entry(entry: str) -> tuple[str, str, int, str]:
    if "://" not in entry:
        raise IntegrationSafetyError(
            "TEST_DATABASE_ALLOWLIST entries must be database URLs"
        )

    try:
        parsed = make_url(entry)
    except (ArgumentError, TypeError, ValueError):
        raise IntegrationSafetyError(
            "TEST_DATABASE_ALLOWLIST contains an invalid database URL"
        ) from None

    if parsed.username or parsed.password:
        raise IntegrationSafetyError(
            "TEST_DATABASE_ALLOWLIST entries must not contain credentials"
        )

    return _identity_from_parsed(
        parsed,
        "TEST_DATABASE_ALLOWLIST entry",
    ).identity


def _allowlist_identities() -> frozenset[tuple[str, str, int, str]]:
    entries: set[tuple[str, str, int, str]] = set()

    for raw_entry in (settings.test_database_allowlist or "").split(","):
        entry = raw_entry.strip()
        if entry:
            entries.add(_parse_allowlist_entry(entry))

    return frozenset(entries)


def _is_local_target(target: IntegrationDatabase) -> bool:
    return target.backend == "sqlite" or target.host in {"", "localhost"}


def _has_test_name(database: str) -> bool:
    return database.endswith(TEST_DATABASE_SUFFIXES)


def is_trusted_test_database(target: IntegrationDatabase) -> bool:
    """True only for a local ``_test`` database or an exact allowlisted endpoint."""

    if _is_local_target(target) and _has_test_name(target.database):
        return True

    return target.identity in _allowlist_identities()


def integration_requested() -> bool:
    """True only when the configuration explicitly opts into integration tests."""

    return (
        settings.environment == "test"
        and bool((settings.test_database_url or "").strip())
        and settings.run_integration_tests
    )


def integration_cli_opt_in(invocation_args: Sequence[str] | None) -> bool:
    """True only for a real ``--run-integration`` pytest invocation argument.

    ``pytest`` exposes ``config.invocation_params.args`` before it applies
    ``PYTEST_ADDOPTS`` and the ``addopts`` ini value. Callers must pass those
    original args so ambient option injection cannot activate cleanup.
    """

    return "--run-integration" in tuple(invocation_args or ())


def destructive_cleanup_opted_in(
    invocation_args: Sequence[str] | None,
) -> bool:
    """All opt-ins required before destructive cleanup may run."""

    return (
        integration_requested()
        and settings.allow_test_db_reset
        and integration_cli_opt_in(invocation_args)
    )


def ensure_single_process(config) -> None:
    """Refuse destructive cleanup under pytest-xdist workers."""

    if hasattr(config, "workerinput"):
        raise IntegrationSafetyError(
            "refusing destructive integration setup under pytest-xdist; "
            "run integration tests in a single process"
        )


def ensure_engine_points_at(engine_url, target: IntegrationDatabase) -> None:
    """Refuse cleanup when the application engine targets another database."""

    if endpoint_from_url(engine_url) != target.endpoint:
        raise IntegrationSafetyError(
            "application engine does not point at the validated test database"
        )


def _validate_test_target(
    *,
    require_run_flag: bool,
    require_reset_flag: bool,
) -> IntegrationDatabase:
    if settings.environment not in ALLOWED_ENVIRONMENTS:
        raise IntegrationSafetyError(
            "refusing destructive integration setup: ENVIRONMENT is not valid"
        )

    if settings.environment == "production":
        raise IntegrationSafetyError(
            "refusing destructive integration setup in production"
        )

    if settings.environment != "test":
        raise IntegrationSafetyError(
            "destructive integration setup requires ENVIRONMENT=test"
        )

    if require_run_flag and not settings.run_integration_tests:
        raise IntegrationSafetyError(
            "refusing destructive integration setup: "
            "RUN_INTEGRATION_TESTS is not enabled"
        )

    if require_reset_flag and not settings.allow_test_db_reset:
        raise IntegrationSafetyError(
            "refusing destructive integration setup: "
            "ALLOW_TEST_DB_RESET is not enabled"
        )

    configured = (settings.test_database_url or "").strip()

    if not configured:
        raise IntegrationSafetyError(
            "refusing destructive integration setup: "
            "TEST_DATABASE_URL is not configured"
        )

    try:
        resolved = resolve_database_url()
    except ValueError:
        raise IntegrationSafetyError(
            "refusing destructive integration setup: "
            "TEST_DATABASE_URL is not configured for ENVIRONMENT=test"
        ) from None

    if resolved.strip() != configured:
        raise IntegrationSafetyError(
            "refusing destructive integration setup: "
            "resolved database URL is not TEST_DATABASE_URL"
        )

    target = _parse_target(resolved, "TEST_DATABASE_URL")
    primary = _parse_target(
        (settings.database_url or "").strip(),
        "DATABASE_URL",
    )

    if target.endpoint == primary.endpoint:
        raise IntegrationSafetyError(
            "refusing destructive integration setup: "
            "TEST_DATABASE_URL is the DATABASE_URL database"
        )

    # Different hostnames can resolve to the same server, and Docker/service
    # aliases commonly do exactly that. The database name is part of the
    # authoritative PostgreSQL identity, so reusing the DATABASE_URL database
    # name is refused even when the configured endpoints differ.
    if target.database == primary.database:
        raise IntegrationSafetyError(
            "refusing destructive integration setup: "
            "TEST_DATABASE_URL names the same database as DATABASE_URL"
        )

    if not is_trusted_test_database(target):
        raise IntegrationSafetyError(
            "refusing destructive integration setup: "
            f"database {target.database!r} is not a trusted test database"
        )

    return target


def validate_integration_database() -> IntegrationDatabase:
    """Fail closed unless cleanup is provably pointed at a disposable test DB.

    Called immediately before the destructive cleanup, not only at collection.
    """

    return _validate_test_target(
        require_run_flag=True,
        require_reset_flag=True,
    )


def validate_migration_target() -> IntegrationDatabase | None:
    """Validate the database Alembic will migrate.

    In ``ENVIRONMENT=test`` the target must be ``TEST_DATABASE_URL``, must not
    be the ``DATABASE_URL`` database, and must be a local ``_test`` database or
    an exact allowlisted endpoint. Ordinary migrations do not require the
    destructive-test opt-ins. Development and production keep using
    ``DATABASE_URL`` and are not restricted here.
    """

    if settings.environment not in ALLOWED_ENVIRONMENTS:
        raise IntegrationSafetyError(
            "refusing migrations: ENVIRONMENT is not valid"
        )

    if settings.environment != "test":
        return None

    return _validate_test_target(
        require_run_flag=False,
        require_reset_flag=False,
    )


@dataclass(frozen=True)
class LiveDatabaseIdentity:
    """Identity reported by the live PostgreSQL connection itself."""

    database: str
    server_address: str | None
    server_port: int | None


def read_live_database_identity(connection) -> LiveDatabaseIdentity:
    """Read the identity of the exact open connection.

    ``current_database()`` is the authoritative database identity. The server
    address and port are inspected for completeness, but they are corroborative
    only: proxies, poolers, NAT and container networking can make them differ
    from the configured hostname without changing the physical database.
    """

    if connection.dialect.name != "postgresql":
        raise IntegrationSafetyError(
            "live identity verification is only implemented for PostgreSQL"
        )

    try:
        row = connection.execute(
            text(
                "SELECT current_database(), "
                "inet_server_addr()::text, inet_server_port()"
            )
        ).one()
    except Exception:
        raise IntegrationSafetyError(
            "could not read the live database identity"
        ) from None

    if row is None:
        raise IntegrationSafetyError(
            "could not read the live database identity"
        )

    database = row[0]
    if not database or not str(database).strip():
        raise IntegrationSafetyError(
            "live database identity did not include a database name"
        )

    server_address = row[1]
    if server_address is not None:
        server_address = str(server_address).strip() or None

    raw_port = row[2]
    if raw_port is None:
        server_port = None
    else:
        try:
            server_port = int(raw_port)
        except (TypeError, ValueError):
            raise IntegrationSafetyError(
                "live database identity reported an invalid server port"
            ) from None

        if server_port <= 0 or server_port > MAX_PORT:
            raise IntegrationSafetyError(
                "live database identity reported an invalid server port"
            )

    return LiveDatabaseIdentity(
        database=str(database),
        server_address=server_address,
        server_port=server_port,
    )


def verify_connection_identity(
    connection,
    target: IntegrationDatabase,
) -> LiveDatabaseIdentity:
    """Verify the live connection before destructive or migration SQL.

    The connection passed in must be the same connection used for the
    subsequent ``TRUNCATE`` or migration. Static endpoint checks and this live
    check are complementary: the static database-name comparison catches
    different hostnames that alias the same prohibited database, while the live
    check proves that the connection actually landed on the validated database.

    No address comparison is treated as proof of physical server identity.
    """

    live = read_live_database_identity(connection)

    primary = _parse_target(
        (settings.database_url or "").strip(),
        "DATABASE_URL",
    )

    if live.database != target.database:
        raise IntegrationSafetyError(
            "live database does not match the validated test database"
        )

    if live.database == primary.database:
        raise IntegrationSafetyError(
            "live database is the DATABASE_URL database"
        )

    if target.host:
        if live.server_address is None:
            raise IntegrationSafetyError(
                "live server identity could not be established"
            )
        if live.server_port is None:
            raise IntegrationSafetyError(
                "live server port could not be established"
            )
        # A local endpoint should not be reached through a port proxy. Remote
        # endpoints are allowed to report a pooler/proxy port; the database
        # name check above remains authoritative.
        if target.host == "localhost" and live.server_port != target.port:
            raise IntegrationSafetyError(
                "live server port does not match the validated test database"
            )
    elif live.server_port is not None and live.server_port != target.port:
        raise IntegrationSafetyError(
            "live server port does not match the validated test database"
        )

    return live
