from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class ApiSettings(BaseSettings):
    """API configuration, read from the same .env the bot uses."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    bot_token: str

    # Signing secret for admin dashboard sessions.
    jwt_secret: str = "dev-only-insecure-secret"
    jwt_ttl_seconds: int = 60 * 60 * 8
    jwt_algorithm: str = "HS256"

    # How long a Mini App initData payload stays acceptable. Telegram does not
    # refresh initData while the app is open, so this cannot be very short.
    init_data_max_age_seconds: int = 60 * 60 * 24

    # Comma-separated browser origins. Kept as a string because pydantic-settings
    # tries to JSON-decode list-typed env vars, which makes a plain
    # "a,b" value a confusing parse error.
    cors_origins: str = ""

    api_base_url: str = "http://localhost:8000"
    webapp_url: str = ""
    admin_web_url: str = ""

    media_cache_dir: Path = Path("media_cache")

    # Set true only in tests/local dev to expose /docs.
    debug: bool = False

    @property
    def allowed_origins(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def is_jwt_secret_insecure(self) -> bool:
        return self.jwt_secret in {"dev-only-insecure-secret", "replace-me-with-a-long-random-string"}


@lru_cache
def get_settings() -> ApiSettings:
    return ApiSettings()
