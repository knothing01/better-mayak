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
    tracker_cron: str = "17 */6 * * *"  # snapshots every 6 h: per-day rating growth needs >1 point a day
    snapshot_interval_hours: float = 6.0  # same, for the in-process scheduler used without Redis
    local_scheduler: bool = True  # run that scheduler when REDIS_URL is empty (single-machine mode)
    tracker_meta_refresh_days: int = 7
    max_tracked_per_user: int = 200
    max_keywords_per_user: int = 50

    # Outbound HTTP politeness (see DATA_SOURCES.md): min seconds between requests to one host.
    http_min_interval_s: float = 1.0
    http_timeout_s: float = 15.0
    http_user_agent: str = "BetterMayak/0.1 (+https://github.com/; public-data tracker)"
    # After a 403/429/anti-bot page, stop calling that host for this many seconds.
    http_block_cooldown_s: int = 6 * 3600

    # Observations (from the scheduled browser refresh / future clients) older than this are rejected.
    observation_max_age_hours: int = 48

    # Phase 3: Fernet key encrypting sellers' API tokens at rest. Generate with:
    #   python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
    secrets_key: str = ""
    seller_sync_cron: str = "41 */6 * * *"
    seller_history_days: int = 90  # first sync depth (WB keeps orders/sales for 90 days)
    # WB official API limits per seller account (seconds between calls to one host).
    wb_api_min_interval_s: float = 61.0
    wb_api_timeout_s: float = 60.0
    wb_finance_period: str = "weekly"  # realization report granularity: weekly (canonical) | daily

    # Phase 4: sales estimator
    estimator: str = "heuristic_v0"

    # Phase 6: monitoring
    monitor_cron: str = "7 * * * *"
    monitor_min_success_rate: float = 0.8
    monitor_min_requests: int = 10
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""
    demo_mode: bool = False
    # DEV ONLY: answer WB public-file requests from captured JSON in this folder (refused when ENV=prod).
    wb_replay_dir: str = ""  # seed and show demo data (never mixed with real users' data)


@lru_cache
def get_settings() -> Settings:
    return Settings()
