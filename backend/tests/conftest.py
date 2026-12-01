"""Tests run against a real PostgreSQL (TEST_DATABASE_URL) and Redis (TEST_REDIS_URL).
All marketplace HTTP is mocked with respx — tests never touch WB."""

import json
import os
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
import respx

os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://mayak@127.0.0.1:5433/mayak_test"
)
os.environ["REDIS_URL"] = os.environ.get("TEST_REDIS_URL", "redis://127.0.0.1:6380/15")
os.environ["JWT_SECRET"] = "test-secret-test-secret-test-secret-32b"
os.environ["LOG_LEVEL"] = "WARNING"
os.environ["SECRETS_KEY"] = "kGQ0yN3cP8tq0F9V2Z1wW5nJ6m2L7r4xS3aB8dE1fH0="  # test-only Fernet key

from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import text

from alembic import command
from app.db import get_engine, get_sessionmaker
from app.deps import enqueue_seller_sync, wb_client
from app.http.fetcher import Fetcher, FetchLogEntry, MemoryCircuitBreaker, MemoryRateLimiter
from app.main import create_app
from app.marketplaces.wb.client import WbPublicClient

FIXTURES = Path(__file__).parent / "fixtures"
ENQUEUED: list[int] = []  # account ids the API asked to sync
BACKEND = Path(__file__).parent.parent
TABLES = ("users, products, tracked_products, snapshots, review_events, keywords, search_observations, fetch_log, "
          "seller_accounts, seller_orders, seller_sales, seller_stocks, seller_finance_rows, seller_ad_spend, "
          "seller_cost_prices, estimator_calibration, color_rating_snapshots")


def load_fixture(name: str) -> object:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


@pytest.fixture(scope="session", autouse=True)
def _migrate() -> Iterator[None]:
    engine = get_engine()
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public;"))
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "alembic"))
    command.upgrade(cfg, "head")
    yield


@pytest.fixture(autouse=True)
def _clean_db() -> Iterator[None]:
    yield
    with get_engine().begin() as conn:
        conn.execute(text(f"TRUNCATE {TABLES} RESTART IDENTITY CASCADE"))


@pytest.fixture
def session():
    s = get_sessionmaker()()
    try:
        yield s
    finally:
        s.close()


@pytest.fixture
def fetch_logs() -> list[FetchLogEntry]:
    return []


@pytest.fixture
def wb_mock() -> Iterator[respx.MockRouter]:
    with respx.mock(assert_all_called=False) as router:
        yield router


@pytest.fixture
def make_wb_client(fetch_logs: list[FetchLogEntry]):
    def _make() -> WbPublicClient:
        fetcher = Fetcher(
            client=httpx.Client(),
            limiter=MemoryRateLimiter(0, sleep=lambda _: None),
            breaker=MemoryCircuitBreaker(),
            log_sink=fetch_logs.append,
            block_cooldown_s=3600,
            sleep=lambda _: None,
        )
        return WbPublicClient(fetcher)

    return _make


@pytest.fixture
def client(make_wb_client) -> Iterator[TestClient]:
    app = create_app()
    shared = make_wb_client()
    app.dependency_overrides[wb_client] = lambda: shared
    app.dependency_overrides[enqueue_seller_sync] = lambda: ENQUEUED.append
    with TestClient(app) as c:
        yield c


@pytest.fixture
def auth_headers(client: TestClient) -> dict[str, str]:
    r = client.post("/api/v1/auth/register", json={"email": "seller@example.com", "password": "correct-horse-1"})
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


CDN = "https://mow-basket-cdn-01.geobasket.ru"
NM = 1845488855
IMT = 4238618362


def mock_wb_product(router: respx.MockRouter, *, price_history: object | None = None) -> None:
    """Mock every public file for product NM (real responses captured 2026-11-30)."""
    base = f"{CDN}/vol18454/part1845488/{NM}/info"
    router.get(f"{base}/ru/card.json").mock(return_value=httpx.Response(200, json=load_fixture("wb/card_1845488855.json")))
    router.get(f"{base}/sellers.json").mock(
        return_value=httpx.Response(200, json=load_fixture("wb/sellers_1845488855.json"))
    )
    router.get(f"https://feedbacks1.wb.ru/feedbacks/v1/{IMT}").mock(
        return_value=httpx.Response(200, json=load_fixture("wb/feedbacks_4238618362.json"))
    )
    if price_history is None:
        router.get(f"{base}/price-history.json").mock(return_value=httpx.Response(404, text="Not Found"))
    else:
        router.get(f"{base}/price-history.json").mock(return_value=httpx.Response(200, json=price_history))
