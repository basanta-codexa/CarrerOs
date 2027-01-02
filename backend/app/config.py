from functools import lru_cache
from urllib.parse import quote_plus

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_DEFAULT_DATABASE_URL = "sqlite+pysqlite:///./storage/careeros.db"


class Settings(BaseSettings):
    app_name: str = "CareerOS"
    environment: str = "development"
    log_level: str = "INFO"
    # repr=False keeps credentials out of logs and tracebacks.
    database_url: str = Field(default=_DEFAULT_DATABASE_URL, repr=False)
    storage_path: str = "./storage/files"
    # Directory of the built frontend; when it exists the app serves it at /.
    # None auto-detects <repo>/frontend/dist (see app.main).
    frontend_dist_path: str | None = None

    # When the discrete Postgres settings are present they take precedence
    # over DATABASE_URL and are composed into a single SQLAlchemy URL.
    db_host: str | None = None
    db_port: int = 5432
    db_name: str | None = None
    db_user: str | None = None
    db_password: SecretStr | None = None
    db_sslmode: str | None = None

    # Shared token for remote API access. When unset the API only answers
    # loopback clients; see app.api.security.
    api_token: SecretStr | None = Field(
        default=None,
        repr=False,
        validation_alias="CAREEROS_API_TOKEN",
    )
    rate_limit_per_minute: int = Field(default=240, ge=0, le=100000)

    # Durable smart-search runner: retry unexpected failures with a delay.
    search_run_max_attempts: int = Field(default=3, ge=1, le=10)
    search_run_retry_delay_seconds: float = Field(default=2.0, ge=0, le=3600)

    # Groq (OpenAI-compatible) powers AI-generated job search queries.
    groq_api_key: SecretStr | None = Field(default=None, repr=False)
    groq_model: str = "openai/gpt-oss-20b"
    groq_api_base: str = "https://api.groq.com/openai/v1"
    groq_timeout_seconds: float = 20.0

    model_config = SettingsConfigDict(
        env_file=".env",
        extra="ignore",
        populate_by_name=True,
    )

    @model_validator(mode="after")
    def _compose_postgres_url(self) -> "Settings":
        if not (self.db_host and self.db_name and self.db_user):
            return self
        user = quote_plus(self.db_user)
        password = (
            quote_plus(self.db_password.get_secret_value())
            if self.db_password is not None
            else ""
        )
        credentials = f"{user}:{password}" if password else user
        url = (
            f"postgresql+psycopg://{credentials}@"
            f"{self.db_host}:{self.db_port}/{self.db_name}"
        )
        if self.db_sslmode:
            url = f"{url}?sslmode={quote_plus(self.db_sslmode)}"
        self.database_url = url
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
