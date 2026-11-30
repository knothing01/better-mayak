"""Read-side queries for the seller's store: turns DB rows into inputs for the pure analytics functions."""

import bisect
import csv
import io
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.analytics import forecast as fc
from app.analytics.pnl import FinRow, PnlResult, compute_pnl
from app.analytics.supply import SkuPlan, WarehouseStock, plan_sku, warehouse_shares
from app.models import AdSpend, CostPrice, FinanceRow, SellerAccount, SellerOrder, SellerStock

MSK_OFFSET = timedelta(hours=3)


def _day_bounds(start: date, end: date) -> tuple[datetime, datetime]:
    return (datetime.combine(start, datetime.min.time(), UTC),
            datetime.combine(end + timedelta(days=1), datetime.min.time(), UTC))


def cost_lookup(session: Session, user_id: int) -> Callable[[int, date], int | None]:
    by_nm: dict[int, list[tuple[date, int]]] = defaultdict(list)
    for c in session.scalars(select(CostPrice).where(CostPrice.user_id == user_id).order_by(CostPrice.valid_from)):
        by_nm[c.nm_id].append((c.valid_from, c.cost_minor))

    def lookup(nm: int, d: date) -> int | None:
        hist = by_nm.get(nm)
        if not hist:
            return None
        i = bisect.bisect_right([h[0] for h in hist], d) - 1
        # A cost entered "from today" also applies to earlier sales if nothing older exists.
        return hist[max(i, 0)][1]

    return lookup


def finance_rows(session: Session, account_id: int, start: date, end: date) -> list[FinRow]:
    q = select(FinanceRow).where(FinanceRow.account_id == account_id, FinanceRow.rr_date >= start,
                                 FinanceRow.rr_date <= end)
    return [
        FinRow(nm_id=r.nm_id, rr_date=r.rr_date, sale_date=r.sale_dt.date() if r.sale_dt else None,
               doc_type=r.doc_type, quantity=r.quantity, retail_amount=r.retail_amount_minor, for_pay=r.for_pay_minor,
               acquiring=r.acquiring_minor, logistics=r.logistics_minor, rebill_logistics=r.rebill_logistics_minor,
               storage=r.storage_minor, acceptance=r.acceptance_minor, penalty=r.penalty_minor,
               deduction=r.deduction_minor, additional_payment=r.additional_payment_minor,
               delivery_count=r.delivery_count, vendor_code=r.vendor_code, title=r.title)
        for r in session.scalars(q)
    ]


def ad_spend_by_nm(session: Session, account_id: int, start: date, end: date) -> dict[int, int]:
    rows = session.execute(
        select(AdSpend.nm_id, func.sum(AdSpend.spend_minor))
        .where(AdSpend.account_id == account_id, AdSpend.day >= start, AdSpend.day <= end)
        .group_by(AdSpend.nm_id)
    ).all()
    return {int(nm): int(s) for nm, s in rows}


def pnl(session: Session, acc: SellerAccount, user_id: int, tax_percent: float, start: date, end: date) -> PnlResult:
    return compute_pnl(finance_rows(session, acc.id, start, end), ad_spend_by_nm(session, acc.id, start, end),
                       cost_lookup(session, user_id), tax_percent)


def daily_orders(session: Session, account_id: int, nm_id: int | None, start: date, end: date) -> dict[date, float]:
    lo, hi = _day_bounds(start, end)
    day = func.date(SellerOrder.date + MSK_OFFSET)  # WB days are Moscow days
    q = (select(day, func.count()).where(SellerOrder.account_id == account_id, SellerOrder.is_cancel.is_(False),
                                         SellerOrder.date >= lo, SellerOrder.date < hi).group_by(day))
    if nm_id is not None:
        q = q.where(SellerOrder.nm_id == nm_id)
    return {d: float(n) for d, n in session.execute(q).all()}


@dataclass
class ForecastResult:
    history: list[tuple[date, float]]
    forecast: fc.Forecast
    backtest: fc.Backtest | None


def forecast_nm(session: Session, account_id: int, nm_id: int | None, today: date, horizon: int = 28,
                history_days: int = 90) -> ForecastResult:
    start = today - timedelta(days=history_days)
    end = today - timedelta(days=1)  # today is incomplete
    series = fc.zero_filled(daily_orders(session, account_id, nm_id, start, end), start, end)
    return ForecastResult(history=series, forecast=fc.forecast(series, horizon), backtest=fc.backtest(series))


def latest_stock_day(session: Session, account_id: int) -> date | None:
    return session.scalar(select(func.max(SellerStock.day)).where(SellerStock.account_id == account_id))


def supply_plans(session: Session, account_id: int, today: date, target_days: int, lead_days: int) -> list[SkuPlan]:
    sday = latest_stock_day(session, account_id)
    stocks: dict[int, list[WarehouseStock]] = defaultdict(list)
    if sday:
        for s in session.scalars(select(SellerStock).where(SellerStock.account_id == account_id,
                                                           SellerStock.day == sday)):
            stocks[int(s.nm_id)].append(WarehouseStock(s.warehouse, s.quantity, s.in_way_from_client or 0))
    lo, hi = _day_bounds(today - timedelta(days=28), today - timedelta(days=1))
    wh_counts: dict[int, dict[str, int]] = defaultdict(dict)
    for nm, wh, n in session.execute(
        select(SellerOrder.nm_id, SellerOrder.warehouse, func.count())
        .where(SellerOrder.account_id == account_id, SellerOrder.is_cancel.is_(False),
               SellerOrder.date >= lo, SellerOrder.date < hi)
        .group_by(SellerOrder.nm_id, SellerOrder.warehouse)
    ).all():
        if nm is not None:
            wh_counts[int(nm)][wh or "—"] = int(n)
    plans = []
    for nm in sorted(set(stocks) | set(wh_counts)):
        demand = forecast_nm(session, account_id, nm, today, horizon=target_days + lead_days)
        daily = (sum(v for _, v in demand.forecast.daily) / len(demand.forecast.daily)) if demand.forecast.daily else 0
        plans.append(plan_sku(nm, stocks.get(nm, []), daily, warehouse_shares(wh_counts.get(nm, {})),
                              target_days, lead_days))
    order = {"out": 0, "critical": 1, "low": 2, "ok": 3, "overstock": 4, "no_demand": 5}
    return sorted(plans, key=lambda p: (order[p.status], -p.send))


def seller_catalog(session: Session, account_id: int) -> dict[int, dict[str, str | None]]:
    """nm_id -> {vendor_code, title, subject} from the seller's own data."""
    out: dict[int, dict[str, str | None]] = {}
    for nm, vc, title, subj in session.execute(
        select(FinanceRow.nm_id, FinanceRow.vendor_code, FinanceRow.title, FinanceRow.subject)
        .where(FinanceRow.account_id == account_id, FinanceRow.nm_id.is_not(None)).distinct(FinanceRow.nm_id)
    ).all():
        if nm is not None:
            out[int(nm)] = {"vendor_code": vc, "title": title, "subject": subj}
    for nm, vc in session.execute(
        select(SellerOrder.nm_id, SellerOrder.vendor_code).where(SellerOrder.account_id == account_id)
        .distinct(SellerOrder.nm_id)
    ).all():
        out.setdefault(int(nm), {"vendor_code": vc, "title": None, "subject": None})
    for nm in session.scalars(select(SellerStock.nm_id).where(SellerStock.account_id == account_id).distinct()):
        out.setdefault(int(nm), {"vendor_code": None, "title": None, "subject": None})
    return out


# ---- cost prices -----------------------------------------------------------------------------------

NM_COLS = ("nm_id", "nmid", "nm", "артикул wb", "артикул вб", "артикул")
VC_COLS = ("vendor_code", "артикул продавца", "supplier_article")
COST_COLS = ("cost", "себестоимость", "cost_price", "цена закупки")
DATE_COLS = ("valid_from", "дата", "date", "с даты")


@dataclass
class CsvImportResult:
    rows: list[tuple[int, int, date]]
    errors: list[tuple[int, str]]


def parse_money_rub(v: str) -> int:
    d = Decimal(v.strip().replace(" ", "").replace(" ", "").replace(",", "."))
    if d < 0 or d > Decimal("100000000"):
        raise InvalidOperation
    return int((d * 100).quantize(Decimal("1")))


def parse_cost_csv(text: str, vendor_to_nm: dict[str, int], default_from: date) -> CsvImportResult:
    text = text.lstrip("﻿")
    sample = text[:2000]
    delim = ";" if sample.count(";") > sample.count(",") else ","
    reader = csv.reader(io.StringIO(text), delimiter=delim)
    header = [h.strip().lower() for h in next(reader, [])]

    def col(names: tuple[str, ...]) -> int | None:
        return next((i for i, h in enumerate(header) if h in names), None)

    nm_i, vc_i, cost_i, date_i = col(NM_COLS), col(VC_COLS), col(COST_COLS), col(DATE_COLS)
    res = CsvImportResult([], [])
    if cost_i is None or (nm_i is None and vc_i is None):
        res.errors.append((1, "header must contain a cost column and nm_id or vendor_code"))
        return res
    for line_no, row in enumerate(reader, start=2):
        if not any(c.strip() for c in row):
            continue
        try:
            nm: int | None = None
            if nm_i is not None and nm_i < len(row) and row[nm_i].strip():
                nm = int(row[nm_i].strip())
            elif vc_i is not None and vc_i < len(row):
                nm = vendor_to_nm.get(row[vc_i].strip())
            if nm is None:
                raise ValueError("unknown product (nm_id or vendor_code not found)")
            cost = parse_money_rub(row[cost_i])
            vf = default_from
            if date_i is not None and date_i < len(row) and row[date_i].strip():
                raw = row[date_i].strip()
                vf = datetime.strptime(raw, "%d.%m.%Y").date() if "." in raw else date.fromisoformat(raw)
            res.rows.append((nm, cost, vf))
        except (ValueError, InvalidOperation, IndexError) as e:
            res.errors.append((line_no, str(e) or "invalid value"))
    return res


def upsert_costs(session: Session, user_id: int, rows: list[tuple[int, int, date]]) -> int:
    if not rows:
        return 0
    dedup = {(nm, vf): cost for nm, cost, vf in rows}
    values = [{"user_id": user_id, "nm_id": nm, "valid_from": vf, "cost_minor": cost}
              for (nm, vf), cost in dedup.items()]
    stmt = pg_insert(CostPrice).values(values)
    session.execute(stmt.on_conflict_do_update(index_elements=["user_id", "nm_id", "valid_from"],
                                               set_={"cost_minor": stmt.excluded.cost_minor}))
    session.commit()
    return len(values)
