"""Application settings, read once from environment variables."""

from functools import lru_cache
from typing import Literal, Self

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings
from sqlalchemy import URL

# The throwaway secrets in docker-compose.yml start with this, so that they can
# be recognised and refused in production.
LOCAL_SECRET_PREFIX = "local-dev-only"  # noqa: S105


class Settings(BaseSettings):
    environment: Literal["local", "test", "production"] = "local"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    # No defaults: a missing value stops the app at startup, instead of letting it
    # run against the wrong database or with a guessable signing key.
    postgres_host: str
    postgres_port: int = 5432
    postgres_user: str
    postgres_password: SecretStr
    postgres_db: str
    jwt_secret: SecretStr = Field(min_length=32)

    jwt_ttl_minutes: int = Field(default=120, gt=0)

    # Per worker process. Workers x (size + overflow) must stay below Postgres'
    # max_connections (100 by default).
    db_pool_size: int = Field(default=10, gt=0)
    db_max_overflow: int = Field(default=5, ge=0)

    # Lets users add pretend money to their wallet. Off unless switched on.
    demo_wallet_enabled: bool = False

    @model_validator(mode="after")
    def refuse_local_secrets_in_production(self) -> Self:
        if self.environment == "production":
            for name in ("postgres_password", "jwt_secret"):
                secret: SecretStr = getattr(self, name)
                if secret.get_secret_value().startswith(LOCAL_SECRET_PREFIX):
                    raise ValueError(f"{name} still has its local development value")
        return self

    @property
    def database_url(self) -> URL:
        # URL.create escapes special characters in the password; an f-string would not.
        return URL.create(
            drivername="postgresql+psycopg",
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value(),
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
