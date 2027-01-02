from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, field_validator
from sqlalchemy.engine import make_url
from pydantic_settings import BaseSettings, SettingsConfigDict


PROJECT_ROOT = Path(__file__).resolve().parents[3]
ALLOWED_ENVIRONMENTS = frozenset({"development", "test", "production"})


class Settings(BaseSettings):
    database_url: str
    test_database_url: str | None = None
    run_integration_tests: bool = False
    allow_test_db_reset: bool = False
    test_database_allowlist: str = ""
    environment: str = "development"
    debug: bool = False
    read_only_api: bool = False
    enable_public_openf1: bool = False
    enable_private_weekend_history: bool = False
    enable_live_fixture: bool = False
    enable_private_car_model: bool = False
    live_ingestion_source: Literal["fixture", "signalr_fixture"] = "fixture"
    live_fixture_origins: str = "http://localhost:8000,http://127.0.0.1:8000"
    cors_origins: str = "http://localhost,http://127.0.0.1"
    redis_url: str = "redis://localhost:6379/0"
    secret_key: str
    api_port: int = Field(default=8000, ge=1024, le=65535)

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        env_ignore_empty=False,
        validate_assignment=True,
        validate_default=True,
        hide_input_in_errors=True,
    )

    @field_validator("environment", mode="before")
    @classmethod
    def validate_environment(cls, value: object) -> str:
        """Normalise and reject any environment outside the supported set."""

        if value is None:
            raise ValueError(
                "ENVIRONMENT must be one of: development, test, production"
            )

        normalised = str(value).strip().lower()

        if normalised not in ALLOWED_ENVIRONMENTS:
            raise ValueError(
                "ENVIRONMENT must be one of: development, test, production"
            )

        return normalised

def validate_runtime_settings(config: Settings) -> None:
    """Fail closed at process startup, before database or provider access.

    Do not echo configuration values. Production remains historical-only;
    the independent private stage has its own authorization checks.
    """
    if config.environment != "production":
        return
    secret = config.secret_key
    if len(secret) < 32 or secret != secret.strip() or len(set(secret)) < 8:
        raise ValueError("Production SECRET_KEY requires a separate strong random value")
    if config.live_ingestion_source != "fixture":
        raise ValueError("Production cannot enable the SignalR fixture adapter")
    if config.enable_private_car_model:
        raise ValueError("Production cannot enable the private car model")
    if config.debug or config.enable_live_fixture or config.enable_private_weekend_history or config.run_integration_tests or config.allow_test_db_reset:
        raise ValueError("Production cannot enable debug, synthetic live fixtures or integration reset flags")
    try:
        url = make_url(config.database_url)
        valid_url = url.drivername == "postgresql+pg8000" and bool(url.host and url.database)
    except Exception:
        valid_url = False
    if not valid_url:
        raise ValueError("Production DATABASE_URL must use PostgreSQL with pg8000")
    origins = [item.strip() for item in config.cors_origins.split(",")]
    try:
        valid_origins = bool(origins) and all(
            (parts := urlsplit(origin)).scheme in {"https", "http"}
            and parts.hostname and "*" not in origin and not parts.username and not parts.password
            and not parts.path and not parts.query and not parts.fragment
            and not any(c.isspace() for c in origin)
            and (parts.port is None or 1 <= parts.port <= 65535)
            for origin in origins
        )
    except ValueError:
        valid_origins = False
    if not valid_origins:
        raise ValueError("Production CORS_ORIGINS must contain explicit origins")


settings = Settings()
validate_runtime_settings(settings)
