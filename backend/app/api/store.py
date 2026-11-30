"""The seller's own store analytics: P&L, unit economics, ABC, stocks, supply plan, forecast."""

from datetime import UTC, date, datetime, timedelta
from typing import Any

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel

from app.analytics.pnl import PnlLine, abc_classes
from app.api.seller import get_account
from app.deps import SessionDep, UserDep
from app.models import SellerAccount, User
from app.seller import service

router = APIRouter(prefix="/api/v1/store", tags=["store"])


class PnlLineOut(BaseModel):
    nm_id: int | None
    vendor_code: str | None
    title: str | None
    abc: str | None
    units_sold: int
    units_returned: int
    units_net: int
    revenue: int
    payout: int
    wb_fee: int
    acquiring: int
    logistics: int
    storage: int
    acceptance: int
    penalties: int
    deductions: int
    additional_payments: int
    ads: int
    cogs: int
    tax: int
    profit: int
    cost_missing_units: int
    ratios: dict[str, float | None]


class SummaryOut(BaseModel):
    start: date
    end: date
    currency: str = "RUB"
    is_demo: bool
    last_sync_at: datetime | None
    tax_percent: float
    total: PnlLineOut
    unallocated: PnlLineOut
    lines: list[PnlLineOut]
    skus_without_cost: list[int]
    abc_counts: dict[str, int]


def _line(ln: PnlLine, abc: str | None) -> PnlLineOut:
    return PnlLineOut(
        nm_id=ln.nm_id, vendor_code=ln.vendor_code, title=ln.title, abc=abc, units_sold=ln.units_sold,
        units_returned=ln.units_returned, units_net=ln.units_net, revenue=ln.revenue, payout=ln.payout,
        wb_fee=ln.wb_fee, acquiring=ln.acquiring, logistics=ln.logistics, storage=ln.storage,
        acceptance=ln.acceptance, penalties=ln.penalties, deductions=ln.deductions,
        additional_payments=ln.additional_payments, ads=ln.ads, cogs=ln.cogs, tax=ln.tax, profit=ln.profit,
        cost_missing_units=ln.cost_missing_units, ratios=ln.ratios(),
    )


def _require_account(session: SessionDep, user: User) -> SellerAccount:
    acc = get_account(session, user)
    if acc is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "not_connected")
    return acc


def _range(start: date | None, end: date | None) -> tuple[date, date]:
    today = datetime.now(UTC).date()
    end = end or today
    start = start or end - timedelta(days=29)
    if start > end or (end - start).days > 366:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_range")
    return start, end


@router.get("/summary", response_model=SummaryOut)
def summary(user: UserDep, session: SessionDep, start: date | None = None, end: date | None = None,
            abc_by: str = Query("revenue", pattern="^(revenue|profit)$")) -> SummaryOut:
    acc = _require_account(session, user)
    start, end = _range(start, end)
    res = service.pnl(session, acc, user.id, user.tax_percent, start, end)
    metric = {ln.nm_id: (ln.revenue if abc_by == "revenue" else ln.profit) for ln in res.lines if ln.nm_id}
    classes = abc_classes(metric)
    counts = {k: sum(1 for v in classes.values() if v == k) for k in "ABC"}
    return SummaryOut(
        start=start, end=end, is_demo=acc.is_demo, last_sync_at=acc.last_sync_at, tax_percent=user.tax_percent,
        total=_line(res.total, None), unallocated=_line(res.unallocated, None),
        lines=[_line(ln, classes.get(ln.nm_id) if ln.nm_id else None) for ln in res.lines],
        skus_without_cost=res.skus_without_cost, abc_counts=counts,
    )


@router.get("/supply")
def supply(user: UserDep, session: SessionDep, target_days: int = Query(30, ge=7, le=180),
           lead_days: int = Query(7, ge=0, le=60)) -> dict[str, Any]:
    acc = _require_account(session, user)
    today = datetime.now(UTC).date()
    plans = service.supply_plans(session, acc.id, today, target_days, lead_days)
    catalog = service.seller_catalog(session, acc.id)
    return {
        "stock_day": service.latest_stock_day(session, acc.id),
        "target_days": target_days, "lead_days": lead_days, "is_demo": acc.is_demo,
        "note": "WB reports most Russian stock as one pool (Склад WB РФ) since Aug 2026; "
                "per-warehouse split uses where orders shipped from in the last 28 days.",
        "items": [
            {"nm_id": p.nm_id, **catalog.get(p.nm_id, {"vendor_code": None, "title": None, "subject": None}),
             "stock": p.stock, "incoming_returns": p.incoming_returns, "daily_demand": p.daily_demand,
             "days_left": p.days_left, "send": p.send, "status": p.status,
             "warehouses": [w.__dict__ for w in p.warehouses]}
            for p in plans
        ],
    }


@router.get("/forecast")
def forecast(user: UserDep, session: SessionDep, nm_id: int | None = None,
             horizon: int = Query(28, ge=7, le=90)) -> dict[str, Any]:
    acc = _require_account(session, user)
    res = service.forecast_nm(session, acc.id, nm_id, datetime.now(UTC).date(), horizon)
    return {
        "nm_id": nm_id, "is_demo": acc.is_demo, "unit": "orders/day",
        "history": [{"date": d, "value": v} for d, v in res.history],
        "forecast": [{"date": d, "value": v} for d, v in res.forecast.daily],
        "level": res.forecast.level, "weekday_factors": res.forecast.weekday_factors,
        "backtest": res.backtest.__dict__ if res.backtest else None,
        "method": "mean of last 28 days × day-of-week factors (shrunk toward 1); backtest on last 14 days",
    }
