"""Instant product analysis: pure math + the API on real-shaped WB data (popular and small product)."""

from datetime import UTC, datetime, timedelta

import httpx
import pytest
import respx
from fastapi.testclient import TestClient

from app.analytics.product_analysis import analyze, run_rate, series
from app.http.replay import ReplayTransport
from tests.conftest import FIXTURES, load_fixture

NOW = datetime(2026, 11, 30, 18, 0, tzinfo=UTC)


def test_run_rate_math() -> None:
    dates = [NOW - timedelta(hours=i * 12) for i in range(20)]  # 20 reviews over ~10 days -> 2/day
    rr = run_rate(dates, NOW - timedelta(days=10), NOW, share=0.25, rate_lo=0.02, rate_hi=0.10, price_minor=30_000)
    assert rr is not None and rr.written_reviews == 20
    assert rr.ratings_per_day == 8.0  # 2 written/day ÷ 0.25
    assert rr.units_per_day_low < rr.units_per_day_mid < rr.units_per_day_high
    assert rr.units_per_day_mid == pytest.approx(8 / (0.02 * 0.10) ** 0.5, rel=0.01)  # ≈ 179
    assert rr.units_30d_mid == round(rr.units_per_day_mid * 30) or abs(rr.units_30d_mid - rr.units_per_day_mid * 30) < 2
    assert rr.revenue_30d_mid_minor == rr.units_30d_mid * 30_000
    assert run_rate([], NOW - timedelta(hours=2), NOW, 0.3, 0.02, 0.1, None) is None  # window too short


def test_series_bucketing() -> None:
    dates = [NOW - timedelta(days=d, hours=1) for d in range(60)]  # one review per day, 20:00 MSK
    weekly, b = series(dates, NOW - timedelta(days=60), NOW, 0.3, 0.02, 0.1)
    # coverage starts 21:00 MSK (partial day skipped), today excluded -> 59 whole days -> 8 whole weeks
    assert b == "week" and len(weekly) == 8 and not any(x.partial for x in weekly)
    assert all(x.written_reviews == 7 for x in weekly)
    assert weekly[-1].end == datetime(2026, 11, 29, 21, 0, tzinfo=UTC)  # = 30.11 00:00 MSK
    daily, b2 = series(dates[:8], NOW - timedelta(days=8), NOW, 0.3, 0.02, 0.1)
    assert b2 == "day" and len(daily) == 7 and all(x.written_reviews == 1 for x in daily)
    assert len({x.start for x in daily}) == 7  # no duplicate days


def test_analyze_short_coverage_and_scopes() -> None:
    card = [NOW - timedelta(hours=i) for i in range(200)]  # ~8 days, all colours
    nm = card[::10]
    a = analyze(nm, card, covered_since=NOW - timedelta(days=8), now=NOW, written_share=0.264,
                rate_lo=0.02, rate_hi=0.10, rate_source="default", price_minor=None)
    assert "short_window" in a.warnings and "no_price" in a.warnings
    assert a.card.run_rate.units_per_day_mid > a.nm.run_rate.units_per_day_mid * 5
    assert a.card.run_rate.window_days == 8.0 and a.card.bucket == "day" and len(a.card.series) == 7
    empty = analyze([], [], None, NOW, None, 0.02, 0.1, "default", None)
    assert empty.nm.run_rate is None and "no_review_data" in empty.warnings


def _client_with_replay(make_wb_client, monkeypatch):
    """WB client whose HTTP goes to the captured fixtures (same code path as production)."""
    import app.marketplaces.wb.client as wbc
    from app.http.fetcher import Fetcher, MemoryCircuitBreaker, MemoryRateLimiter

    fetcher = Fetcher(httpx.Client(transport=ReplayTransport(FIXTURES / "wb")), MemoryRateLimiter(0, sleep=lambda _: None),
                      MemoryCircuitBreaker(), lambda e: None, 3600, sleep=lambda _: None)
    return wbc.WbPublicClient(fetcher)


def test_analysis_api_popular_product(client: TestClient, auth_headers, make_wb_client, monkeypatch) -> None:
    from app.deps import wb_client

    replay = _client_with_replay(make_wb_client, monkeypatch)
    client.app.dependency_overrides[wb_client] = lambda: replay
    p = client.post("/api/v1/lookup", json={"ref": "https://www.wildberries.ru/catalog/16001948/detail.aspx"},
                    headers=auth_headers).json()
    assert p["brand"] == "UZcotton" and p["seller_inn"] == "7724409915"
    a = client.get(f"/api/v1/products/{p['id']}/analysis", headers=auth_headers).json()
    assert a["is_estimate"] and a["group_size"] == 10 and a["group_rating_count"] == 365072
    assert a["rating_distribution"]["5"] == 10672
    assert a["written_share"] == pytest.approx(96419 / 365072, abs=1e-3)
    card, nm = a["card"]["run_rate"], a["nm"]["run_rate"]
    assert card["written_reviews"] == 1000 and nm["written_reviews"] == 41
    assert 6 < card["window_days"] < 10  # only ~8 days of reviews are public for a hit product
    assert card["units_per_day_low"] < card["units_per_day_mid"] < card["units_per_day_high"]
    assert "short_window" in a["warnings"]
    assert len(a["card"]["series"]) >= 7 and a["card"]["bucket"] == "day"
    # price: WB's frozen archive is used and labelled, user price overrides it
    assert a["price_source"].startswith("backfill:")
    a2 = client.get(f"/api/v1/products/{p['id']}/analysis?price_minor=30600", headers=auth_headers).json()
    assert a2["price_source"] == "user"
    assert a2["card"]["run_rate"]["revenue_30d_mid_minor"] == a2["card"]["run_rate"]["units_30d_mid"] * 30600


def test_analysis_api_small_product_full_coverage(client: TestClient, auth_headers, wb_mock: respx.MockRouter) -> None:
    from tests.conftest import NM, mock_wb_product

    mock_wb_product(wb_mock)
    pid = client.post("/api/v1/lookup", json={"ref": str(NM)}, headers=auth_headers).json()["id"]
    a = client.get(f"/api/v1/products/{pid}/analysis", headers=auth_headers).json()
    assert a["card"]["run_rate"]["window_days"] == pytest.approx(30, abs=0.1)  # whole history covered
    assert "short_window" not in a["warnings"] and "no_price" in a["warnings"]
    assert a["nm"]["run_rate"]["written_reviews"] == 2
    assert load_fixture("wb/feedbacks_4238618362.json")["feedbackCountWithText"] == 2


def test_series_is_timezone_independent() -> None:
    from datetime import timezone

    yerevan = timezone(timedelta(hours=4))
    dates = [NOW - timedelta(days=d, hours=1) for d in range(10)]
    a, _ = series(dates, NOW - timedelta(days=10), NOW, 0.3, 0.02, 0.1)
    b, _ = series([d.astimezone(yerevan) for d in dates], (NOW - timedelta(days=10)).astimezone(yerevan),
                  NOW.astimezone(yerevan), 0.3, 0.02, 0.1)
    assert [(x.start, x.written_reviews) for x in a] == [(x.start, x.written_reviews) for x in b]
    assert a[0].start.hour == 21 and a[0].start.tzinfo == UTC  # Moscow midnight
