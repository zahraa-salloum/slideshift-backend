"""Application settings, read once from the environment (and `.env` in development).

Every tunable value lives here so there is one place to look. Secrets are typed as
`SecretStr` so they never appear in logs or reprs by accident.
"""

from decimal import Decimal
from functools import lru_cache
from typing import Literal

from pydantic import AnyHttpUrl, Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

Environment = Literal["development", "test", "production"]

_DEV_SECRET = "dev-only-secret-change-me-dev-only-secret-change-me"  # noqa: S105


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_prefix="SLIDESHIFT_",
        extra="ignore",
        case_sensitive=False,
    )

    environment: Environment = "development"
    app_name: str = "SlideShift API"
    api_prefix: str = "/api/v1"

    database_url: str = "postgresql+asyncpg://slideshift:slideshift@localhost:5432/slideshift"
    database_echo: bool = False

    # Auth
    jwt_secret: SecretStr = SecretStr(_DEV_SECRET)
    jwt_algorithm: Literal["HS256"] = "HS256"
    jwt_issuer: str = "slideshift-api"
    jwt_audience: str = "slideshift-web"
    access_token_minutes: int = Field(default=15, ge=1, le=60)
    refresh_token_days: int = Field(default=14, ge=1, le=60)
    password_reset_minutes: int = Field(default=30, ge=5, le=120)

    # Web client
    frontend_origin: AnyHttpUrl = AnyHttpUrl("http://localhost:4200")
    allowed_hosts: list[str] = ["localhost", "127.0.0.1", "testserver"]

    # Limits
    default_monthly_limit_usd: Decimal = Decimal("20.00")
    max_request_body_bytes: int = 1_048_576  # JSON bodies; uploads get their own limit
    login_rate_limit: str = "10/minute"
    signup_rate_limit: str = "5/minute"
    reset_rate_limit: str = "5/minute"
    upload_rate_limit: str = "10/minute"
    max_upload_bytes: int = Field(default=80 * 1024 * 1024, ge=1_048_576, le=80 * 1024 * 1024)

    # Pipeline. Lecturers never see the model name. "mock" is the offline fake model.
    pipeline_provider: Literal["mock", "gemini", "azure_openai"] = "mock"
    pipeline_model: str = "mock-model"
    # Image model for "New picture with AI" on a figure. "mock" draws offline, for free.
    image_provider: Literal["mock", "gemini"] = "mock"
    image_model: str = "mock-image"
    # Voice of Video mode (pipeline/tts.py): "edge" needs the network on the worker, "windows" a
    # Windows worker, "mock" is silent and offline, like the mock model.
    video_voice: Literal["mock", "edge", "edge_ava", "edge_brian", "windows"] = "mock"
    # Model of the visual director call of Video mode (pipeline/video_director.py). Empty: the
    # pipeline model. A stronger model plans the pictures much better, for under a cent a chapter.
    video_director_model: str = ""
    worker_poll_seconds: float = Field(default=2.0, ge=0.1, le=60)
    # A running run whose worker has not reported for this long is marked as failed.
    run_stale_seconds: int = Field(default=180, ge=30, le=3600)

    # Development only: password for the demo account created by scripts/seed.py.
    demo_password: SecretStr | None = None

    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def cookie_secure(self) -> bool:
        # Browsers drop Secure cookies on plain http://localhost in some setups, so only
        # production requires it. Production must run behind HTTPS.
        return self.is_production

    @model_validator(mode="after")
    def _check_production_secrets(self) -> "Settings":
        if self.is_production:
            secret = self.jwt_secret.get_secret_value()
            if secret == _DEV_SECRET or len(secret) < 32:
                raise ValueError("SLIDESHIFT_JWT_SECRET must be set to 32+ random characters")
            if self.frontend_origin.scheme != "https":
                raise ValueError("SLIDESHIFT_FRONTEND_ORIGIN must use https in production")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
