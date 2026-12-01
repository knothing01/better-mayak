from datetime import UTC, datetime, timedelta

import httpx
import respx
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import FetchLog, Snapshot
from tests.conftest import CDN, NM, load_fixture, mock_wb_product

# ---- auth ------------------------------------------------------------------------------------------


def test_register_login_me(client: TestClient) -> None:
    r = client.post("/api/v1/auth/register", json={"email": "A@Example.com", "password": "password123"})
    assert r.status_code == 201
    assert client.post("/api/v1/auth/register", json={"email": "a@example.com", "password": "password123"}).status_code == 409
    assert client.post("/api/v1/auth/login", json={"email": "a@example.com", "password": "wrong-pass"}).status_code == 401
    tok = client.post("/api/v1/auth/login", json={"email": "a@example.com", "password": "password123"}).json()
    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tok['access_token']}"})
    assert me.status_code == 200 and me.json()["email"] == "a@example.com"
    assert me.json()["data_sharing_consent"] is False


def test_auth_rejects_bad_tokens_and_weak_passwords(client: TestClient) -> None:
    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.get("/api/v1/auth/me", headers={"Authorization": "Bearer garbage"}).status_code == 401
    assert client.post("/api/v1/auth/register", json={"email": "x@example.com", "password": "short"}).status_code == 422
    too_long = "я" * 40  # 80 bytes > bcrypt's 72
    assert client.post("/api/v1/auth/register", json={"email": "x@example.com", "password": too_long}).status_code == 422


def test_consent_flag(client: TestClient, auth_headers: dict[str, str]) -> None:
    r = client.put("/api/v1/auth/me/consent", json={"data_sharing": True}, headers=auth_headers)
    assert r.json()["data_sharing_consent"] is True and r.json()["data_sharing_consent_at"]
    r = client.put("/api/v1/auth/me/consent", json={"data_sharing": False}, headers=auth_headers)
    assert r.json()["data_sharing_consent"] is False and r.json()["data_sharing_consent_at"] is None


# ---- lookup / tracking -----------------------------------------------------------------------------


def test_lookup_by_link_returns_public_data(client: TestClient, auth_headers, wb_mock: respx.MockRouter) -> None:
    mock_wb_product(wb_mock)
    r = client.post("/api/v1/lookup", json={"ref": f"https://www.wildberries.ru/catalog/{NM}/detail.aspx?size=1"},
                    headers=auth_headers)
    assert r.status_code == 200, r.text
    p = r.json()
    assert p["external_id"] == str(NM) and p["name"] == "Футболка из вафельного полотна"
    assert p["brand"] == "ТВОЕ" and p["seller_inn"] == "7706741162" and p["subject"] == "Футболки"
    assert p["latest"]["rating"] == 5.0 and p["latest"]["review_count"] == 10
    assert p["latest"]["price_minor"] is None  # the server never has live price (D2)
    assert p["tracked"] is True  # a lookup starts tracking, so per-day measurements build up
    # Review list is complete for this product (2 written reviews of 2) => full coverage.
    assert p["reviews_last_30d"]["complete"] is True
    assert p["reviews_last_30d"]["reviews"] == 2  # both reviews are in Nov 2026 (fixed fixture dates)

    # Second lookup within 6h is served from the DB (no new HTTP calls).
    calls = wb_mock.calls.call_count
    assert client.post("/api/v1/lookup", json={"ref": str(NM)}, headers=auth_headers).status_code == 200
    assert wb_mock.calls.call_count == calls


def test_lookup_requires_auth_and_valid_ref(client: TestClient, auth_headers) -> None:
    assert client.post("/api/v1/lookup", json={"ref": str(NM)}).status_code == 401
    assert client.post("/api/v1/lookup", json={"ref": "not a product"}, headers=auth_headers).status_code == 422


def test_lookup_unknown_product_404(client: TestClient, auth_headers, wb_mock: respx.MockRouter) -> None:
    wb_mock.get(url__regex=r".*/card\.json").mock(return_value=httpx.Response(404))
    assert client.post("/api/v1/lookup", json={"ref": "99999999"}, headers=auth_headers).status_code == 404


def test_lookup_blocked_returns_503_and_logs(client: TestClient, auth_headers, wb_mock: respx.MockRouter,
                                             fetch_logs) -> None:
    route = wb_mock.get(url__regex=r".*geobasket\.ru/.*").mock(return_value=httpx.Response(403))
    r = client.post("/api/v1/lookup", json={"ref": str(NM)}, headers=auth_headers)
    assert r.status_code == 503 and r.json()["detail"] == "marketplace_unavailable"
    assert route.call_count == 3  # one try per mirror, no retries after a 403
    assert all(not e.ok and e.status == 403 for e in fetch_logs)


def test_track_list_history_untrack(client: TestClient, auth_headers, wb_mock: respx.MockRouter) -> None:
    mock_wb_product(wb_mock, price_history=load_fixture("wb/price_history_16001948.json"))
    r = client.post("/api/v1/products", json={"ref": str(NM)}, headers=auth_headers)
    assert r.status_code == 201 and r.json()["tracked"] is True
    pid = r.json()["id"]
    # idempotent
    assert client.post("/api/v1/products", json={"ref": str(NM)}, headers=auth_headers).status_code == 201
    lst = client.get("/api/v1/products", headers=auth_headers).json()
    assert [p["id"] for p in lst] == [pid]

    h = client.get(f"/api/v1/products/{pid}/history?days=365", headers=auth_headers).json()
    assert len(h["prices"]) == 12 and {p["source"] for p in h["prices"]} == {"backfill"}
    assert h["ratings"][0]["review_count"] == 10
    assert sum(x["count"] for x in h["reviews_daily"]) == 2

    rs = client.get(f"/api/v1/products/{pid}/reviews?start=2026-11-18&end=2026-11-24", headers=auth_headers).json()
    assert rs["reviews"] == 1 and rs["days"] == 7 and rs["complete"] is True

    assert client.delete(f"/api/v1/products/{pid}", headers=auth_headers).status_code == 204
    assert client.get("/api/v1/products", headers=auth_headers).json() == []


def test_products_are_per_user(client: TestClient, auth_headers, wb_mock: respx.MockRouter) -> None:
    mock_wb_product(wb_mock)
    client.post("/api/v1/products", json={"ref": str(NM)}, headers=auth_headers)
    other = client.post("/api/v1/auth/register", json={"email": "b@example.com", "password": "password123"}).json()
    hb = {"Authorization": f"Bearer {other['access_token']}"}
    assert client.get("/api/v1/products", headers=hb).json() == []


# ---- extension observations + keyword positions --------------------------------------------------


def _obs(**kw):
    base = {"external_id": str(NM), "observed_at": datetime.now(UTC).isoformat(), "price_minor": 47100,
            "wallet_price_minor": 45600, "old_price_minor": 209900, "currency": "RUB", "rating": 5.0,
            "review_count": 10, "stock_visible": 100}
    base.update(kw)
    return base


def test_product_observations(client: TestClient, auth_headers, session: Session) -> None:
    r = client.post("/api/v1/observations/products", headers=auth_headers, json={"items": [
        _obs(),
        _obs(price_minor=47000),  # same hour => deduplicated
        _obs(observed_at=(datetime.now(UTC) - timedelta(days=5)).isoformat()),  # too old
        _obs(observed_at=(datetime.now(UTC) + timedelta(hours=1)).isoformat()),  # future
    ]})
    assert r.json() == {"accepted": 1, "ignored": 3}
    snap = session.scalars(select(Snapshot)).one()
    assert snap.source == "extension" and snap.price_minor == 47100 and snap.stock_capped is True

    lookup = client.get("/api/v1/products/1", headers=auth_headers).json()
    assert lookup["latest"]["price_minor"] == 47100 and lookup["latest"]["price_source"] == "extension"


def test_observation_validation(client: TestClient, auth_headers) -> None:
    bad = [_obs(price_minor=-1), _obs(rating=7), _obs(external_id="abc"), _obs(currency="rub")]
    for b in bad:
        assert client.post("/api/v1/observations/products", headers=auth_headers, json={"items": [b]}).status_code == 422
    assert client.post("/api/v1/observations/products", json={"items": [_obs()]}).status_code == 401


def test_search_positions_flow(client: TestClient, auth_headers, wb_mock: respx.MockRouter) -> None:
    mock_wb_product(wb_mock)
    pid = client.post("/api/v1/products", json={"ref": str(NM)}, headers=auth_headers).json()["id"]
    search = {"query": "Футболка  мужская", "observed_at": datetime.now(UTC).isoformat(),
              "items": [{"external_id": "11111111", "position": 1}, {"external_id": str(NM), "position": 7, "is_ad": True}]}

    # Nobody tracks this query yet => not stored (we don't collect unrelated searches).
    r0 = client.post("/api/v1/observations/search", json=search, headers=auth_headers)
    assert r0.status_code == 200, r0.text
    assert r0.json()["accepted"] == 0

    kw = client.post("/api/v1/keywords", json={"query": "футболка мужская"}, headers=auth_headers).json()
    assert client.post("/api/v1/observations/search", json=search, headers=auth_headers).json()["accepted"] == 2
    pos = client.get(f"/api/v1/keywords/{kw['id']}/positions", headers=auth_headers).json()
    pts = next(p for p in pos["products"] if p["product_id"] == pid)["points"]
    assert len(pts) == 1 and pts[0]["position"] == 7 and pts[0]["is_ad"] is True and pts[0]["depth"] == 7

    assert client.delete(f"/api/v1/keywords/{kw['id']}", headers=auth_headers).status_code == 204
    assert client.get("/api/v1/keywords", headers=auth_headers).json() == []


def test_health(client: TestClient) -> None:
    r = client.get("/health")
    assert r.status_code == 200 and r.json() == {"status": "ok", "db": "ok", "redis": "ok"}


def test_fetch_log_sink_persists(session: Session) -> None:
    from app.http.fetcher import FetchLogEntry
    from app.wiring import db_log_sink

    db_log_sink(FetchLogEntry(datetime.now(UTC), "wb.card", CDN, True, 200, None, 12))
    row = session.scalars(select(FetchLog)).one()
    assert row.source == "wb.card" and row.ok is True


def test_manual_price(client: TestClient, auth_headers, session: Session) -> None:
    r = client.post("/api/v1/observations/products", headers=auth_headers,
                    json={"items": [_obs(source="manual", price_minor=99900)]})
    assert r.json()["accepted"] == 1
    assert session.scalars(select(Snapshot)).one().source == "manual"
