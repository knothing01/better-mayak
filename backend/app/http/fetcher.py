"""Polite outbound JSON fetching for marketplace public data.

Rules (DATA_SOURCES.md): <= 1 request/s per host, honest User-Agent, retry only transient errors,
and on 403/429/anti-bot page STOP calling that host for a cooldown period — never work around it.
Every request is recorded (FetchLogEntry) so Phase 6 monitoring can compute success rates.
"""

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol
from urllib.parse import urlparse

import httpx
import redis


class Blocked(Exception):
    """The host refused us (403/429/challenge) or is in cooldown. Do not retry around it."""

    def __init__(self, host: str, status: int | None, reason: str):
        super().__init__(f"{host}: {reason} (status={status})")
        self.host, self.status, self.reason = host, status, reason


class FetchFailed(Exception):
    pass


@dataclass(frozen=True)
class FetchResult:
    status: int
    data: Any  # parsed JSON, or None for 404


@dataclass(frozen=True)
class FetchLogEntry:
    ts: datetime
    source: str
    host: str
    ok: bool
    status: int | None
    error: str | None
    latency_ms: int | None


class RateLimiter(Protocol):
    def wait(self, host: str) -> None: ...


class CircuitBreaker(Protocol):
    def is_open(self, host: str) -> bool: ...
    def open(self, host: str, seconds: int) -> None: ...


class MemoryRateLimiter:
    def __init__(self, min_interval_s: float, sleep: Callable[[float], None] = time.sleep,
                 clock: Callable[[], float] = time.monotonic):
        self._min, self._sleep, self._clock = min_interval_s, sleep, clock
        self._last: dict[str, float] = {}
        self._lock = threading.Lock()

    def wait(self, host: str) -> None:
        with self._lock:
            now = self._clock()
            last = self._last.get(host)
            delay = 0.0 if last is None else max(0.0, last + self._min - now)
            self._last[host] = now + delay
        if delay > 0:
            self._sleep(delay)


class RedisRateLimiter:
    """Cross-process limiter (API + several Celery workers share one budget per host)."""

    def __init__(self, client: redis.Redis, min_interval_s: float, sleep: Callable[[float], None] = time.sleep):
        self._r, self._ms, self._sleep = client, max(1, int(min_interval_s * 1000)), sleep

    def wait(self, host: str) -> None:
        key = f"rl:{host}"
        while not self._r.set(key, "1", nx=True, px=self._ms):
            ttl = self._r.pttl(key)
            self._sleep(max(ttl, 10) / 1000)


class MemoryCircuitBreaker:
    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self._until: dict[str, float] = {}
        self._clock = clock

    def is_open(self, host: str) -> bool:
        return self._until.get(host, 0) > self._clock()

    def open(self, host: str, seconds: int) -> None:
        self._until[host] = self._clock() + seconds


class RedisCircuitBreaker:
    def __init__(self, client: redis.Redis):
        self._r = client

    def is_open(self, host: str) -> bool:
        return bool(self._r.exists(f"blocked:{host}"))

    def open(self, host: str, seconds: int) -> None:
        self._r.set(f"blocked:{host}", "1", ex=seconds)


def _looks_like_challenge(resp: httpx.Response) -> bool:
    ctype = resp.headers.get("content-type", "")
    return "text/html" in ctype


class Fetcher:
    MAX_ATTEMPTS = 3

    def __init__(
        self,
        client: httpx.Client,
        limiter: RateLimiter,
        breaker: CircuitBreaker,
        log_sink: Callable[[FetchLogEntry], None],
        block_cooldown_s: int,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self._c, self._lim, self._br, self._log = client, limiter, breaker, log_sink
        self._cooldown, self._sleep = block_cooldown_s, sleep

    def _record(self, source: str, host: str, ok: bool, status: int | None, error: str | None,
                latency_ms: int | None) -> None:
        self._log(FetchLogEntry(datetime.now(UTC), source, host, ok, status, error, latency_ms))

    def _backoff(self, attempt: int) -> None:
        if attempt < self.MAX_ATTEMPTS - 1:  # no pointless sleep after the last attempt
            self._sleep(0.5 * 2**attempt)

    def report_shape_error(self, source: str, url: str, message: str) -> None:
        """Valid HTTP response but unexpected JSON shape: counts as a failure for monitoring."""
        self._record(source, urlparse(url).hostname or "?", False, 200, f"shape: {message}"[:500], None)

    def get_json(self, url: str, source: str) -> FetchResult:
        host = urlparse(url).hostname or "?"
        if self._br.is_open(host):
            raise Blocked(host, None, "cooldown after previous block")

        last_err = "unknown"
        for attempt in range(self.MAX_ATTEMPTS):
            self._lim.wait(host)
            t0 = time.monotonic()
            try:
                resp = self._c.get(url)
            except httpx.TransportError as e:
                last_err = f"{type(e).__name__}: {e}"[:500]
                self._record(source, host, False, None, last_err, None)
                self._backoff(attempt)
                continue
            latency = int((time.monotonic() - t0) * 1000)
            status = resp.status_code

            if status in (403, 429) or (status == 200 and _looks_like_challenge(resp)):
                reason = "anti-bot page" if status == 200 else f"HTTP {status}"
                self._record(source, host, False, status, reason, latency)
                self._br.open(host, self._cooldown)
                raise Blocked(host, status, reason)
            if status == 404:
                # Expected for some files (e.g. price-history of new products); not a scraping failure.
                self._record(source, host, True, status, None, latency)
                return FetchResult(404, None)
            if status >= 500:
                last_err = f"HTTP {status}"
                self._record(source, host, False, status, last_err, latency)
                self._backoff(attempt)
                continue
            if status != 200:
                self._record(source, host, False, status, f"HTTP {status}", latency)
                raise FetchFailed(f"{url}: HTTP {status}")
            try:
                data = resp.json()
            except ValueError:
                self._record(source, host, False, status, "invalid JSON", latency)
                raise FetchFailed(f"{url}: invalid JSON") from None
            self._record(source, host, True, status, None, latency)
            return FetchResult(200, data)
        raise FetchFailed(f"{url}: {last_err}")
