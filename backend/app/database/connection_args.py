import ssl

from app.config.settings import settings


def get_connect_args(*, migration=False) -> dict:
    """Verify production TLS identity; bound runtime socket and query operations.

    Migrations have a separate, longer operator-controlled budget. Local/CI
    have no mandated TLS server; preserve pg8000's existing local negotiation.
    """
    args = {"timeout": 60 if migration else 10}
    if not migration:
        args["startup_params"] = {"statement_timeout": "8000", "lock_timeout": "3000"}
    if settings.environment == "production":
        args["ssl_context"] = ssl.create_default_context()
    return args
