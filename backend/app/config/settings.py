from pathlib import Path

from pydantic import field_validator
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
    debug: bool = True
    read_only_api: bool = False
    enable_public_openf1: bool = False
    enable_live_fixture: bool = False
    live_fixture_origins: str = "http://localhost:8000,http://127.0.0.1:8000"
    cors_origins: str = "http://localhost,http://127.0.0.1"
    redis_url: str = "redis://localhost:6379/0"
    secret_key: str
    api_port: int = 8000

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        env_ignore_empty=False,
        validate_assignment=True,
        validate_default=True,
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

    def model_validate(self, *args, **kwargs):
        """Validate that SECRET_KEY is set in production."""
        instance = super().model_validate(*args, **kwargs)
        if instance.environment == "production" and not instance.secret_key:
            raise ValueError(
                "SECRET_KEY must be set when ENVIRONMENT=production. "
                "Generate with: python -c \"import secrets; print(secrets.token_hex(32))\""
            )
        return instance


settings = Settings()
print("Settings loaded successfully")
print(f"CORS_ORIGINS: {settings.cors_origins}")
print(f"API_PORT: {settings.api_port}")