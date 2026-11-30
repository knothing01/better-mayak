"""Syncs a seller's own WB data into our tables. Each dataset is independent: one failing (e.g. the token has
no «Продвижение» category) does not stop the others. Status per dataset is kept in account.sync_state."""

from collections.abc import Callable, Iterable
from dataclasses import asdict
from datetime import UTC, date, datetime, timedelta
from typing import Any

import structlog
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.models import AdSpend, FinanceRow, SellerAccount, SellerOrder, SellerSale, SellerStock
from app.seller import wb_api
from app.seller.wb_api import InvalidToken, SellerApiError, WbSellerApi

log = structlog.get_logger(__name__)

CHUNK = 2000


def _upsert(session: Session, model: Any, rows: list[dict[str, Any]], keys: list[str]) -> int:
    n = 0
    for i in range(0, len(rows), CHUNK):
        part = rows[i:i + CHUNK]
        stmt = pg_insert(model).values(part)
        update_cols = {c: stmt.excluded[c] for c in part[0] if c not in keys}
        session.execute(stmt.on_conflict_do_update(index_elements=keys, set_=update_cols))
        n += len(part)
    return n


def _iso(dt: datetime) -> str:
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S")


def sync_orders(session: Session, acc: SellerAccount, api: WbSellerApi, start: datetime) -> int:
    total = 0
    cursor = acc.orders_cursor or _iso(start)
    for page in api.orders(cursor):
        recs = [r for r in (wb_api.parse_order(x) for x in page) if r]
        rows = [{"account_id": acc.id, **asdict(r)} for r in recs]
        if rows:
            total += _upsert(session, SellerOrder, rows, ["account_id", "srid"])
        last = page[-1].get("lastChangeDate")
        if last:
            acc.orders_cursor = str(last)
        session.commit()
    return total


def sync_sales(session: Session, acc: SellerAccount, api: WbSellerApi, start: datetime) -> int:
    total = 0
    cursor = acc.sales_cursor or _iso(start)
    for page in api.sales(cursor):
        recs = [r for r in (wb_api.parse_sale(x) for x in page) if r]
        rows = [{"account_id": acc.id, **asdict(r)} for r in recs]
        if rows:
            total += _upsert(session, SellerSale, rows, ["account_id", "sale_id"])
        last = page[-1].get("lastChangeDate")
        if last:
            acc.sales_cursor = str(last)
        session.commit()
    return total


def store_stock_snapshot(session: Session, account_id: int, day: date, recs: Iterable[wb_api.StockRec]) -> int:
    agg: dict[tuple[int, str], dict[str, Any]] = {}
    for r in recs:
        k = (r.nm_id, r.warehouse[:200])
        a = agg.setdefault(k, {"account_id": account_id, "day": day, "nm_id": r.nm_id, "warehouse": k[1],
                               "quantity": 0, "in_way_to_client": None, "in_way_from_client": None})
        a["quantity"] += r.quantity
        for f in ("in_way_to_client", "in_way_from_client"):
            v = getattr(r, f)
            if v is not None:
                a[f] = (a[f] or 0) + v
    session.execute(delete(SellerStock).where(SellerStock.account_id == account_id, SellerStock.day == day))
    if agg:
        session.execute(pg_insert(SellerStock).values(list(agg.values())))
    return len(agg)


def sync_stocks(session: Session, acc: SellerAccount, api: WbSellerApi, today: date) -> int:
    recs = [r for r in (wb_api.parse_stock(x) for x in api.stocks()) if r]
    n = store_stock_snapshot(session, acc.id, today, recs)
    session.commit()
    return n


def sync_finance(session: Session, acc: SellerAccount, api: WbSellerApi, today: date, history_days: int,
                 period: str) -> int:
    last = session.scalar(select(func.max(FinanceRow.rr_date)).where(FinanceRow.account_id == acc.id))
    # Re-read the last 3 weeks: WB adds corrections to recent reports.
    start = max(last - timedelta(days=21), today - timedelta(days=history_days)) if last else \
        today - timedelta(days=history_days)
    total = 0
    for page in api.finance(start, today, period=period):
        recs = [r for r in (wb_api.parse_finance(x) for x in page) if r]
        rows = [{"account_id": acc.id, **asdict(r)} for r in recs]
        if rows:
            total += _upsert(session, FinanceRow, rows, ["account_id", "rrd_id"])
        session.commit()
    return total


def sync_ads(session: Session, acc: SellerAccount, api: WbSellerApi, today: date, first: bool) -> int:
    start = today - timedelta(days=30 if first else 7)
    total = 0
    # fullstats allows a bounded interval per call; go in 7-day windows.
    win_start = start
    while win_start <= today:
        win_end = min(win_start + timedelta(days=6), today)
        recs = api.ad_spend(win_start, win_end)
        rows = [{"account_id": acc.id, **asdict(r)} for r in recs]
        if rows:
            total += _upsert(session, AdSpend, rows, ["account_id", "day", "advert_id", "nm_id"])
        session.commit()
        win_start = win_end + timedelta(days=1)
    return total


DATASETS = ("orders", "sales", "stocks", "finance", "ads")


def sync_account(session: Session, acc: SellerAccount, api: WbSellerApi, history_days: int,
                 finance_period: str = "weekly", now: Callable[[], datetime] = lambda: datetime.now(UTC),
                 only: Iterable[str] = DATASETS) -> dict[str, Any]:
    started = now()
    today = started.date()
    start = started - timedelta(days=history_days)
    first = acc.last_sync_at is None
    state: dict[str, Any] = dict(acc.sync_state or {})
    jobs: dict[str, Callable[[], int]] = {
        "orders": lambda: sync_orders(session, acc, api, start),
        "sales": lambda: sync_sales(session, acc, api, start),
        "stocks": lambda: sync_stocks(session, acc, api, today),
        "finance": lambda: sync_finance(session, acc, api, today, history_days, finance_period),
        "ads": lambda: sync_ads(session, acc, api, today, first),
    }
    invalid = False
    for name in only:
        try:
            rows = jobs[name]()
            state[name] = {"ok": True, "rows": rows, "at": now().isoformat(), "error": None}
        except InvalidToken as e:
            session.rollback()
            state[name] = {"ok": False, "rows": 0, "at": now().isoformat(), "error": "no_access"}
            log.warning("seller_sync_no_access", account_id=acc.id, dataset=name, error=str(e))
            invalid = invalid or name in ("orders", "sales")
        except SellerApiError as e:
            session.rollback()
            state[name] = {"ok": False, "rows": 0, "at": now().isoformat(), "error": str(e)[:300]}
            log.warning("seller_sync_failed", account_id=acc.id, dataset=name, error=str(e))
    acc = session.merge(acc)
    acc.sync_state = state
    acc.last_sync_at = started
    acc.status = "invalid_token" if invalid else ("ok" if all(v.get("ok") for v in state.values()) else "partial")
    acc.last_error = next((f"{k}: {v['error']}" for k, v in state.items() if not v.get("ok")), None)
    session.commit()
    log.info("seller_sync_done", account_id=acc.id, status=acc.status,
             rows={k: v.get("rows") for k, v in state.items()})
    return state
