"""Seller API client, sync into DB, and the store/seller REST endpoints (WB official API mocked)."""

from datetime import UTC, date, datetime, timedelta

import httpx
import pytest
import respx
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.http.fetcher import MemoryRateLimiter
from app.models import FinanceRow, SellerAccount, SellerOrder, SellerSale, SellerStock, User
from app.seller import crypto, wb_api
from app.seller.sync import sync_account
from app.seller.wb_api import InvalidToken, WbSellerApi
from tests.conftest import ENQUEUED

NOW = datetime(2026, 11, 30, 9, 0, tzinfo=UTC)
TOKEN = "eyJhbGciOiJFUzI1NiJ9.test-token-value.signature-abcd"


def api() -> WbSellerApi:
    return WbSellerApi(TOKEN, "acc1", MemoryRateLimiter(0, sleep=lambda _: None), httpx.Client(),
                       sleep=lambda _: None)


def order(srid, nm, day, wh="Склад WB РФ", cancel=False):
    return {"date": f"{day}T10:00:00", "lastChangeDate": f"{day}T11:00:00", "warehouseName": wh,
            "regionName": "Московская", "supplierArticle": f"VC-{nm}", "nmId": nm, "priceWithDisc": 1000.0,
            "finishedPrice": 900.0, "isCancel": cancel, "srid": srid}


def fin(rrd, nm, doc, oper, qty=0, retail="0", for_pay="0", **extra):
    r = {"rrdId": rrd, "reportId": 900, "rrDate": "2026-11-20", "saleDt": "2026-11-19T12:00:00", "nmId": nm,
         "vendorCode": f"VC-{nm}", "title": "Футболка", "subjectName": "Футболки", "brandName": "Бренд",
         "docTypeName": doc, "sellerOperName": oper, "quantity": qty, "retailAmount": retail, "forPay": for_pay,
         "retailPriceWithDisc": retail, "acquiringFee": "0", "deliveryService": "0", "paidStorage": "0",
         "paidAcceptance": "0", "penalty": "0", "deduction": "0", "additionalPayment": "0",
         "commissionPercent": 25.5, "deliveryAmount": 0, "returnAmount": 0, "officeName": "Коледино"}
    r.update(extra)
    return r


# ---- parsers ---------------------------------------------------------------------------------------


def test_money_and_aliases() -> None:
    assert wb_api.to_minor("1284.01") == 128401 and wb_api.to_minor(10.005) == 1001 and wb_api.to_minor("x") == 0
    new = wb_api.parse_finance(fin(1, 5, "Продажа", "Продажа", 1, "1000.50", "800.25", deliveryService="55.1",
                                   paidStorage="3"))
    old = wb_api.parse_finance({"rrd_id": 1, "rr_dt": "2026-11-20", "nm_id": 5, "doc_type_name": "Продажа",
                                "supplier_oper_name": "Продажа", "quantity": 1, "retail_amount": 1000.5,
                                "ppvz_for_pay": 800.25, "delivery_rub": 55.1, "storage_fee": 3})
    assert new is not None and old is not None
    for f in ("rrd_id", "nm_id", "retail_amount_minor", "for_pay_minor", "logistics_minor", "storage_minor"):
        assert getattr(new, f) == getattr(old, f)
    assert new.logistics_minor == 5510 and new.rr_date == date(2026, 11, 20)


def test_order_sale_stock_parsers() -> None:
    o = wb_api.parse_order(order("s1", 7, "2026-11-20"))
    assert o and o.nm_id == 7 and o.price_with_disc_minor == 100_000
    assert o.date == datetime(2026, 11, 20, 7, 0, tzinfo=UTC)  # 10:00 MSK
    s = wb_api.parse_sale({"saleID": "R123", "date": "2026-11-20T10:00:00", "nmId": 7, "forPay": "500"})
    assert s and s.is_return and s.for_pay_minor == 50_000
    st = wb_api.parse_stock({"nmId": 7, "warehouseName": "Казань", "quantity": 3, "inWayFromClient": 1})
    assert st and st.quantity == 3 and st.in_way_from_client == 1
    assert wb_api.parse_order({"nmId": 1}) is None


def test_fullstats_parser_v2_and_v3_shapes() -> None:
    v2 = [{"advertId": 11, "days": [{"date": "2026-11-20T00:00:00+03:00", "apps": [
        {"nm": [{"nmId": 7, "sum": 100.5}, {"nmId": 8, "sum": 1}]}, {"nm": [{"nmId": 7, "sum": 0.5}]}]}]}]
    v3 = [{"advertId": 11, "days": [{"date": "2026-11-20", "apps": [{"nms": [{"nmId": 7, "sum": 101}]}]}]}]
    a, b = wb_api.parse_fullstats(v2), wb_api.parse_fullstats(v3)
    assert {(r.nm_id, r.spend_minor) for r in a} == {(7, 10100), (8, 100)}
    assert [(r.nm_id, r.spend_minor) for r in b] == [(7, 10100)]
    assert wb_api.advert_ids({"adverts": [{"advert_list": [{"advertId": 3}, {"advertId": 1}]}]}) == [1, 3]


# ---- HTTP behaviour ---------------------------------------------------------------------------------


@respx.mock
def test_auth_header_paging_and_errors() -> None:
    route = respx.get("https://statistics-api.wildberries.ru/api/v1/supplier/orders").mock(
        side_effect=[httpx.Response(429, headers={"X-Ratelimit-Retry": "1"}),
                     httpx.Response(200, json=[order("a", 1, "2026-11-20")])])
    pages = list(api().orders("2026-09-01T00:00:00"))
    assert len(pages) == 1 and route.call_count == 2
    assert route.calls[-1].request.headers["Authorization"] == TOKEN

    respx.get("https://statistics-api.wildberries.ru/api/v1/supplier/sales").mock(return_value=httpx.Response(401))
    with pytest.raises(InvalidToken):
        list(api().sales("2026-09-01T00:00:00"))


@respx.mock
def test_finance_cursor_paging() -> None:
    route = respx.post("https://finance-api.wildberries.ru/api/finance/v1/sales-reports/detailed").mock(
        side_effect=[httpx.Response(200, json=[fin(1, 7, "Продажа", "Продажа"), fin(2, 7, "", "Логистика")]),
                     httpx.Response(200, json=[fin(3, 7, "", "Хранение")]),
                     httpx.Response(204)])
    pages = list(api().finance(date(2026, 9, 1), date(2026, 11, 30)))
    assert [len(p) for p in pages] == [2, 1]
    import json
    bodies = [json.loads(c.request.content) for c in route.calls]
    assert [b["rrdId"] for b in bodies] == [0, 2, 3] and bodies[0]["period"] == "weekly"


# ---- full sync into the DB -----------------------------------------------------------------------------


def _mock_seller_api(router: respx.MockRouter) -> None:
    days = [(NOW - timedelta(days=i)).date().isoformat() for i in range(1, 40)]
    orders = [order(f"o{i}-{j}", 7, d) for i, d in enumerate(days) for j in range(3)]
    orders += [order(f"k{i}", 8, d, wh="Казань") for i, d in enumerate(days[:10])]
    router.get("https://statistics-api.wildberries.ru/api/v1/supplier/orders").mock(
        return_value=httpx.Response(200, json=orders))
    router.get("https://statistics-api.wildberries.ru/api/v1/supplier/sales").mock(return_value=httpx.Response(200, json=[
        {"saleID": "S1", "srid": "o1-0", "date": f"{days[0]}T10:00:00", "lastChangeDate": f"{days[0]}T11:00:00",
         "nmId": 7, "forPay": "800", "priceWithDisc": "1000"}]))
    router.get("https://statistics-api.wildberries.ru/api/v1/supplier/stocks").mock(return_value=httpx.Response(200, json=[
        {"nmId": 7, "warehouseName": "Склад WB РФ", "quantity": 40, "inWayFromClient": 2},
        {"nmId": 7, "warehouseName": "Склад WB РФ", "quantity": 5},
        {"nmId": 8, "warehouseName": "Казань", "quantity": 500}]))
    router.post("https://finance-api.wildberries.ru/api/finance/v1/sales-reports/detailed").mock(
        side_effect=[httpx.Response(200, json=[
            fin(1, 7, "Продажа", "Продажа", 10, "10000", "8000", acquiringFee="150"),
            fin(2, 7, "Возврат", "Возврат", 1, "1000", "800"),
            fin(3, 7, "", "Логистика", deliveryService="500", deliveryAmount=11),
            fin(4, None, "", "Хранение", paidStorage="300", nmId=0)]),
            httpx.Response(204)])
    router.get("https://advert-api.wildberries.ru/adv/v1/promotion/count").mock(
        return_value=httpx.Response(200, json={"adverts": [{"advert_list": [{"advertId": 11}]}]}))
    router.post("https://advert-api.wildberries.ru/adv/v2/fullstats").mock(return_value=httpx.Response(200, json=[
        {"advertId": 11, "days": [{"date": days[0], "apps": [{"nm": [{"nmId": 7, "sum": 250}]}]}]}]))


def _account(session, user_email="seller@example.com") -> SellerAccount:
    user = session.scalar(select(User).where(User.email == user_email))
    acc = SellerAccount(user_id=user.id, marketplace="wb", token_encrypted=crypto.encrypt(TOKEN),
                        token_hint=crypto.hint(TOKEN), status="pending", sync_state={})
    session.add(acc)
    session.commit()
    return acc


def test_sync_then_store_endpoints(client: TestClient, auth_headers, session, wb_mock: respx.MockRouter) -> None:
    _mock_seller_api(wb_mock)
    acc = _account(session)
    state = sync_account(session, acc, api(), history_days=90, now=lambda: NOW)
    assert all(v["ok"] for v in state.values()), state
    assert session.scalar(select(SellerAccount.status)) == "ok"
    assert len(session.scalars(select(SellerOrder)).all()) == 39 * 3 + 10
    assert len(session.scalars(select(SellerSale)).all()) == 1
    stocks = {(s.nm_id, s.warehouse): s.quantity for s in session.scalars(select(SellerStock))}
    assert stocks == {(7, "Склад WB РФ"): 45, (8, "Казань"): 500}
    assert len(session.scalars(select(FinanceRow)).all()) == 4

    # Idempotent: a second sync doesn't duplicate.
    _mock_seller_api(wb_mock)
    sync_account(session, session.get(SellerAccount, acc.id), api(), history_days=90, now=lambda: NOW)
    assert len(session.scalars(select(FinanceRow)).all()) == 4

    # Cost prices via CSV (Excel-style: semicolon, comma decimals, vendor code instead of nm).
    csv_text = "Артикул продавца;Себестоимость;Дата\nVC-7;300,50;01.11.2026\nUNKNOWN;10\nVC-8;abc\n"
    r = client.post("/api/v1/seller/cost-prices/import", headers=auth_headers,
                    files={"file": ("costs.csv", csv_text.encode("cp1251"), "text/csv")})
    assert r.status_code == 200 and r.json()["imported"] == 1 and len(r.json()["errors"]) == 2
    costs = client.get("/api/v1/seller/cost-prices", headers=auth_headers).json()
    assert {c["nm_id"]: c["cost_minor"] for c in costs} == {7: 30050, 8: None}

    client.put("/api/v1/seller/settings", json={"tax_percent": 6}, headers=auth_headers)
    s = client.get("/api/v1/store/summary?start=2026-11-01&end=2026-11-30", headers=auth_headers).json()
    t = s["total"]
    assert t["revenue"] == 900_000 and t["payout"] == 720_000 and t["logistics"] == 50_000
    assert t["storage"] == 30_000 and s["unallocated"]["storage"] == 30_000
    l7 = next(x for x in s["lines"] if x["nm_id"] == 7)
    assert l7["units_net"] == 9 and l7["cogs"] == 9 * 30050 and l7["tax"] == 54_000
    assert l7["ads"] == 25_000  # 250 ₽ spent on 29 Nov
    assert l7["profit"] == 720_000 - 50_000 - 25_000 - 9 * 30050 - 54_000
    assert l7["abc"] == "A" and s["tax_percent"] == 6

    sup = client.get("/api/v1/store/supply?target_days=30&lead_days=7", headers=auth_headers).json()
    items = {i["nm_id"]: i for i in sup["items"]}
    assert items[7]["stock"] == 45 and items[7]["daily_demand"] == pytest.approx(3, rel=0.3)
    assert items[7]["status"] in ("critical", "low") and items[7]["send"] > 0
    assert items[8]["status"] in ("overstock", "no_demand")

    f = client.get("/api/v1/store/forecast?nm_id=7&horizon=14", headers=auth_headers).json()
    assert len(f["forecast"]) == 14 and f["backtest"]["wape"] is not None


def test_connect_status_disconnect(client: TestClient, auth_headers, session) -> None:
    ENQUEUED.clear()
    assert client.get("/api/v1/seller/status", headers=auth_headers).json()["connected"] is False
    r = client.post("/api/v1/seller/wb/connect", json={"token": TOKEN}, headers=auth_headers)
    assert r.status_code == 202 and r.json()["token_hint"] == "…abcd"
    assert TOKEN not in r.text  # the token is never returned
    acc = session.scalar(select(SellerAccount))
    assert acc.token_encrypted != TOKEN and crypto.decrypt(acc.token_encrypted) == TOKEN
    assert [acc.id] == ENQUEUED
    assert client.post("/api/v1/seller/sync", headers=auth_headers).status_code == 202
    assert client.post("/api/v1/seller/wb/connect", json={"token": "bad token with spaces 123"},
                       headers=auth_headers).status_code == 422
    assert client.delete("/api/v1/seller/wb", headers=auth_headers).status_code == 204
    assert client.get("/api/v1/store/summary", headers=auth_headers).status_code == 404


def test_sync_invalid_token_marks_account(session, client, auth_headers, wb_mock: respx.MockRouter) -> None:
    wb_mock.route(host__regex=r".*wildberries\.ru").mock(return_value=httpx.Response(401))
    acc = _account(session)
    sync_account(session, acc, api(), history_days=90, now=lambda: NOW)
    acc = session.get(SellerAccount, acc.id)
    session.refresh(acc)
    assert acc.status == "invalid_token" and acc.sync_state["orders"]["error"] == "no_access"


def test_estimate_endpoint(client: TestClient, auth_headers, wb_mock: respx.MockRouter) -> None:
    from tests.conftest import NM, mock_wb_product

    mock_wb_product(wb_mock)
    pid = client.post("/api/v1/lookup", json={"ref": str(NM)}, headers=auth_headers).json()["id"]
    e = client.get(f"/api/v1/products/{pid}/estimate?start=2026-11-01&end=2026-11-30&price_minor=45600",
                   headers=auth_headers).json()
    assert e["is_estimate"] is True and e["basis"]["written_reviews"] == 2
    assert e["basis"]["written_share"] == 0.2  # 2 written of 10 ratings
    assert e["units_low"] <= e["units_mid"] <= e["units_high"] and e["currency"] == "RUB"
    assert e["revenue_mid_minor"] == e["units_mid"] * 45600 and e["confidence"] == "low"
    assert client.get(f"/api/v1/products/{pid}/estimate?start=2026-11-30&end=2026-11-01",
                      headers=auth_headers).status_code == 422
