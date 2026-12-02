"""Database URL resolution shared by the application, Alembic and tests."""

from app.config.settings import ALLOWED_ENVIRONMENTS, settings


def resolve_database_url() -> str:
    """Return the database URL the application should use.

    Only an explicit ``ENVIRONMENT=test`` may redirect traffic to
    ``TEST_DATABASE_URL``. Outside the test environment this always returns
    ``DATABASE_URL``, so a stray test URL can never redirect the running
    application. Unknown environments fail closed.

    Error messages never include the URL, because it may contain credentials.
    """

    if settings.environment not in ALLOWED_ENVIRONMENTS:
        raise ValueError("ENVIRONMENT is not valid")

    test_url = (settings.test_database_url or "").strip()

    if settings.environment == "test":
        if not test_url:
            # Never fall back to DATABASE_URL in the test environment: a
            # missing test URL must fail closed, not point at development or
            # production data.
            raise ValueError(
                "TEST_DATABASE_URL is not configured for ENVIRONMENT=test"
            )

        return test_url

    application_url = (settings.database_url or "").strip()

    if not application_url:
        raise ValueError("DATABASE_URL is not configured")

    return application_url
