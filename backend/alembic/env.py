from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from app.config.integration_safety import (
    validate_migration_target,
    verify_connection_identity,
)
from app.database.base import Base
from app.database.models import TrackModel
from app.database.connection_args import get_connect_args
from app.database.urls import resolve_database_url


config = context.config


if config.config_file_name is not None:
    fileConfig(config.config_file_name)


# Static target validation runs before any online or offline migration. It
# refuses the DATABASE_URL database even when a different hostname aliases it
# by comparing authoritative database names, and it never opens a connection.
MIGRATION_TARGET = validate_migration_target()

config.set_main_option(
    "sqlalchemy.url",
    resolve_database_url(),
)


target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode.

    Offline mode emits SQL without a live connection, so only the static
    target validation above can be applied. The database-name comparison in
    that validation refuses aliases of the DATABASE_URL database; live server
    identity cannot be proven without a connection.
    """

    url = config.get_main_option("sqlalchemy.url")

    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode."""

    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
        connect_args=get_connect_args(migration=True),
    )

    with connectable.connect() as connection:
        # In a test environment, prove the exact connection that will run the
        # migration is on the validated database before configuring Alembic or
        # executing any migration SQL. Roll back the read-only verification
        # transaction before Alembic starts its own.
        if MIGRATION_TARGET is not None:
            verify_connection_identity(connection, MIGRATION_TARGET)
            connection.rollback()

        context.configure(
            connection=connection,
            target_metadata=target_metadata,
        )

        with context.begin_transaction():
            context.run_migrations()

if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()