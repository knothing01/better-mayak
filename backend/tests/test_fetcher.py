import httpx
import pytest
import respx

from app.http.fetcher import (
    Blocked,
    Fetcher,
    FetchFailed,
    FetchLogEntry,
    MemoryCircuitBreaker,
    MemoryRateLimiter,
)

URL = "https://cdn.example/x.json"


def make(logs: list[FetchLogEntry], breaker: MemoryCircuitBreaker | None = None) -> Fetcher:
    return Fetcher(httpx.Client(), MemoryRateLimiter(0, sleep=lambda _: None), breaker or MemoryCircuitBreaker(),
                   logs.append, block_cooldown_s=3600, sleep=lambda _: None)


def test_rate_limiter_spaces_requests_per_host() -> None:
    now = [0.0]
    slept: list[float] = []

    def sleep(d: float) -> None:
        slept.append(d)
        now[0] += d

    lim = MemoryRateLimiter(1.0, sleep=sleep, clock=lambda: now[0])
    lim.wait("a")
    lim.wait("a")
    lim.wait("b")  # other host: no wait
    now[0] += 0.4
    lim.wait("a")
    assert slept == [1.0, pytest.approx(0.6)]


@respx.mock
def test_ok_json_is_logged() -> None:
    respx.get(URL).mock(return_value=httpx.Response(200, json={"a": 1}))
    logs: list[FetchLogEntry] = []
    res = make(logs).get_json(URL, "t")
    assert res.status == 200 and res.data == {"a": 1}
    assert [(e.ok, e.status, e.host) for e in logs] == [(True, 200, "cdn.example")]


@respx.mock
def test_404_is_not_a_failure() -> None:
    respx.get(URL).mock(return_value=httpx.Response(404))
    logs: list[FetchLogEntry] = []
    assert make(logs).get_json(URL, "t").data is None
    assert logs[0].ok is True


@pytest.mark.parametrize("resp", [httpx.Response(403), httpx.Response(429),
                                  httpx.Response(200, text="<html>challenge</html>",
                                                 headers={"content-type": "text/html"})])
@respx.mock
def test_block_opens_breaker_and_never_retries(resp: httpx.Response) -> None:
    route = respx.get(URL).mock(return_value=resp)
    logs: list[FetchLogEntry] = []
    breaker = MemoryCircuitBreaker()
    f = make(logs, breaker)
    with pytest.raises(Blocked):
        f.get_json(URL, "t")
    assert route.call_count == 1
    assert breaker.is_open("cdn.example")
    with pytest.raises(Blocked):  # refused locally, no HTTP call
        f.get_json(URL, "t")
    assert route.call_count == 1
    assert logs[0].ok is False


@respx.mock
def test_5xx_retried_then_success() -> None:
    route = respx.get(URL).mock(side_effect=[httpx.Response(502), httpx.Response(200, json=[])])
    logs: list[FetchLogEntry] = []
    assert make(logs).get_json(URL, "t").data == []
    assert route.call_count == 2
    assert [e.ok for e in logs] == [False, True]


@respx.mock
def test_transport_errors_exhaust_retries() -> None:
    respx.get(URL).mock(side_effect=httpx.ConnectError("boom"))
    logs: list[FetchLogEntry] = []
    with pytest.raises(FetchFailed):
        make(logs).get_json(URL, "t")
    assert len(logs) == Fetcher.MAX_ATTEMPTS


@respx.mock
def test_invalid_json_fails() -> None:
    respx.get(URL).mock(return_value=httpx.Response(200, text="not json", headers={"content-type": "application/json"}))
    with pytest.raises(FetchFailed):
        make([]).get_json(URL, "t")


def test_redis_limiter_and_breaker() -> None:
    import os

    import redis as redis_lib

    from app.http.fetcher import RedisCircuitBreaker, RedisRateLimiter

    r = redis_lib.Redis.from_url(os.environ["REDIS_URL"])
    r.delete("rl:h", "blocked:h")
    slept: list[float] = []
    lim = RedisRateLimiter(r, 0.05, sleep=lambda s: (slept.append(s), __import__("time").sleep(s)))
    lim.wait("h")
    lim.wait("h")  # must wait for the key to expire
    assert slept and sum(slept) > 0
    br = RedisCircuitBreaker(r)
    assert not br.is_open("h")
    br.open("h", 5)
    assert br.is_open("h")
    r.delete("rl:h", "blocked:h")


def test_wiring_uses_memory_limiter_without_redis(monkeypatch):
    from app import wiring
    from app.config import get_settings
    from app.http.fetcher import MemoryCircuitBreaker, MemoryRateLimiter

    monkeypatch.setenv("REDIS_URL", "")
    get_settings.cache_clear()
    try:
        assert not wiring.redis_enabled()
        assert isinstance(wiring._limiter(1.0), MemoryRateLimiter)
        assert wiring._limiter(1.0) is wiring._limiter(1.0)  # one shared budget per process
        assert isinstance(wiring._breaker(), MemoryCircuitBreaker)
    finally:
        get_settings.cache_clear()
