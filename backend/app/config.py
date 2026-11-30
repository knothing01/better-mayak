"""Application settings. Every variable is documented in /.env.example."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    env: str = "dev"
    log_level: str = "INFO"

    database_url: str = "postgresql+psycopg://mayak:mayak@localhost:5432/mayak"
    redis_url: str = "redis://localhost:6379/0"

    jwt_secret: str = "dev-only-change-me"
    jwt_algorithm: str = "HS256"
    jwt_ttl_minutes: int = 60 * 24

    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])

    # Tracker: 5-field cron in UTC. Default 03:17 UTC (off-peak, not on the hour).
    tracker_cron: str = "17 3 * * *"
    tracker_meta_refresh_days: int = 7
    max_tracked_per_user: int = 200
    max_keywords_per_user: int = 50

    # Outbound HTTP politeness (see DATA_SOURCES.md): min seconds between requests to one host.
    http_min_interval_s: float = 1.0
    http_timeout_s: float = 15.0
    http_user_agent: str = "BetterMayak/0.1 (+https://github.com/; public-data tracker)"
    # After a 403/429/anti-bot page, stop calling that host for this many seconds.
    http_block_cooldown_s: int = 6 * 3600

    # Extension observations older than this are rejected.
    observation_max_age_hours: int = 48


@lru_cache
def get_settings() -> Settings:
    return Settings()
