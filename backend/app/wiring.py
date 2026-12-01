"""Builds infrastructure objects (Redis, HTTP fetcher, WB client). Overridden in tests."""

from functools import lru_cache

import httpx
import redis
import structlog

from app.config import get_settings
from app.db import get_sessionmaker
from app.http.fetcher import (
    Fetcher,
    FetchLogEntry,
    MemoryCircuitBreaker,
    MemoryRateLimiter,
    RedisCircuitBreaker,
    RedisRateLimiter,
)
from app.marketplaces.wb.client import WbPublicClient
from app.models import FetchLog, SellerAccount
from app.seller import crypto
from app.seller.wb_api import WbSellerApi

log = structlog.get_logger(__name__)


@lru_cache
def get_redis() -> redis.Redis:
    return redis.Redis.from_url(get_settings().redis_url)


def redis_enabled() -> bool:
    """REDIS_URL empty = single-process local mode: limits and breaker live in memory, no Celery worker."""
    return bool(get_settings().redis_url.strip())


@lru_cache
def _memory_limiter(min_interval_s: float) -> MemoryRateLimiter:
    return MemoryRateLimiter(min_interval_s)


@lru_cache
def _memory_breaker() -> MemoryCircuitBreaker:
    return MemoryCircuitBreaker()


def _limiter(min_interval_s: float) -> MemoryRateLimiter | RedisRateLimiter:
    if redis_enabled():
        return RedisRateLimiter(get_redis(), min_interval_s)
    return _memory_limiter(min_interval_s)


def _breaker() -> MemoryCircuitBreaker | RedisCircuitBreaker:
    return RedisCircuitBreaker(get_redis()) if redis_enabled() else _memory_breaker()


def db_log_sink(entry: FetchLogEntry) -> None:
    """Writes fetch logs in their own transaction so they survive a rolled-back tracker transaction."""
    try:
        with get_sessionmaker()() as s:
            s.add(FetchLog(ts=entry.ts, source=entry.source, host=entry.host, ok=entry.ok,
                           status=entry.status, error=entry.error, latency_ms=entry.latency_ms))
            s.commit()
    except Exception as e:  # monitoring must never break fetching
        log.warning("fetch_log_write_failed", error=str(e))


@lru_cache
def _http_client() -> httpx.Client:
    s = get_settings()
    if s.wb_replay_dir:
        if s.env == "prod":
            raise RuntimeError("WB_REPLAY_DIR must not be set in production")
        from app.http.replay import ReplayTransport

        log.warning("wb_replay_mode", folder=s.wb_replay_dir)
        return httpx.Client(transport=ReplayTransport(s.wb_replay_dir))
    return httpx.Client(
        timeout=s.http_timeout_s,
        headers={"User-Agent": s.http_user_agent, "Accept": "application/json"},
        follow_redirects=True,
    )


def build_wb_client() -> WbPublicClient:
    s = get_settings()
    fetcher = Fetcher(
        client=_http_client(),
        limiter=_limiter(s.http_min_interval_s),
        breaker=_breaker(),
        log_sink=db_log_sink,
        block_cooldown_s=s.http_block_cooldown_s,
    )
    return WbPublicClient(fetcher)


def build_seller_api(acc: SellerAccount) -> WbSellerApi:
    """Official API client for one seller. Limits are per account, so the limiter key includes its id."""
    s = get_settings()
    return WbSellerApi(
        token=crypto.decrypt(acc.token_encrypted),
        account_key=f"acc{acc.id}",
        limiter=_limiter(s.wb_api_min_interval_s),
        client=httpx.Client(timeout=s.wb_api_timeout_s, headers={"User-Agent": s.http_user_agent}),
    )
