"""P&L and unit economics from the WB realization report (pure, unit-tested). All money in kopecks.

Method (matches how WB's own report adds up):
  revenue      = Σ retail_amount over sale rows − Σ over return rows        (buyer price after seller discount)
  payout       = Σ for_pay over sale rows − Σ over return rows              ("к перечислению за товар")
  wb_fee       = revenue − payout                                           (commission incl. acquiring)
  expenses     = logistics + rebill logistics + storage + acceptance + penalties + deductions − additional payments
  ads          = Promotion API spend (not in the report when paid from the ad balance)
  cogs         = Σ net units × unit cost (cost effective on the sale date)
  tax          = revenue × tax%                                             (optional, e.g. УСН 6%)
  profit       = payout − expenses − ads − cogs − tax
Rows without nmId (account-level storage, penalties, deductions) are kept in an "unallocated" bucket:
they count in the total, never spread across SKUs.
"""

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date

SALE = "продажа"
RETURN = "возврат"


@dataclass(frozen=True)
class FinRow:
    nm_id: int | None
    rr_date: date
    sale_date: date | None
    doc_type: str | None
    quantity: int
    retail_amount: int
    for_pay: int
    acquiring: int
    logistics: int
    rebill_logistics: int
    storage: int
    acceptance: int
    penalty: int
    deduction: int
    additional_payment: int
    delivery_count: int = 0
    vendor_code: str | None = None
    title: str | None = None


@dataclass
class PnlLine:
    nm_id: int | None
    vendor_code: str | None = None
    title: str | None = None
    units_sold: int = 0
    units_returned: int = 0
    deliveries: int = 0
    revenue: int = 0
    payout: int = 0
    acquiring: int = 0
    logistics: int = 0
    storage: int = 0
    acceptance: int = 0
    penalties: int = 0
    deductions: int = 0
    additional_payments: int = 0
    ads: int = 0
    cogs: int = 0
    tax: int = 0
    cost_missing_units: int = 0  # units sold without a cost price => cogs/profit understated

    @property
    def units_net(self) -> int:
        return self.units_sold - self.units_returned

    @property
    def wb_fee(self) -> int:
        return self.revenue - self.payout

    @property
    def expenses(self) -> int:
        return self.logistics + self.storage + self.acceptance + self.penalties + self.deductions \
            - self.additional_payments

    @property
    def profit(self) -> int:
        return self.payout - self.expenses - self.ads - self.cogs - self.tax

    def ratios(self) -> dict[str, float | None]:
        def div(a: float, b: float) -> float | None:
            return round(a / b, 4) if b else None

        return {
            "margin": div(self.profit, self.revenue),
            "roi": div(self.profit, self.cogs) if self.cost_missing_units == 0 else None,
            "wb_fee_share": div(self.wb_fee, self.revenue),
            "avg_price": div(self.revenue, self.units_net),
            "logistics_per_unit": div(self.logistics, self.deliveries or self.units_sold),
            "profit_per_unit": div(self.profit, self.units_net),
            "buyout_share": div(self.units_net, self.units_sold),
        }


@dataclass
class PnlResult:
    lines: list[PnlLine]
    unallocated: PnlLine
    total: PnlLine
    skus_without_cost: list[int] = field(default_factory=list)


def _sign(doc_type: str | None) -> int:
    d = (doc_type or "").strip().lower()
    if d.startswith(SALE):
        return 1
    if d.startswith(RETURN):
        return -1
    return 0


def compute_pnl(rows: Iterable[FinRow], ad_spend: Mapping[int, int], cost_of: Callable[[int, date], int | None],
                tax_percent: float = 0.0) -> PnlResult:
    by_nm: dict[int | None, PnlLine] = {}
    for r in rows:
        line = by_nm.setdefault(r.nm_id, PnlLine(nm_id=r.nm_id))
        line.vendor_code = line.vendor_code or r.vendor_code
        line.title = line.title or r.title
        s = _sign(r.doc_type)
        if s and r.quantity:
            if s > 0:
                line.units_sold += r.quantity
            else:
                line.units_returned += r.quantity
            if r.nm_id is not None:
                cost = cost_of(r.nm_id, r.sale_date or r.rr_date)
                if cost is None:
                    line.cost_missing_units += r.quantity * (1 if s > 0 else -1)
                else:
                    line.cogs += s * r.quantity * cost
        if s:
            line.revenue += s * r.retail_amount
            line.payout += s * r.for_pay
            line.acquiring += s * r.acquiring
        line.deliveries += r.delivery_count
        line.logistics += r.logistics + r.rebill_logistics
        line.storage += r.storage
        line.acceptance += r.acceptance
        line.penalties += r.penalty
        line.deductions += r.deduction
        line.additional_payments += r.additional_payment

    for nm, spend in ad_spend.items():
        by_nm.setdefault(nm, PnlLine(nm_id=nm)).ads += spend

    for line in by_nm.values():
        line.tax = round(line.revenue * tax_percent / 100)
        line.cost_missing_units = max(0, line.cost_missing_units)

    unallocated = by_nm.pop(None, PnlLine(nm_id=None))
    lines = sorted(by_nm.values(), key=lambda x: -x.revenue)
    total = PnlLine(nm_id=None)
    for ln in [*lines, unallocated]:
        for f in ("units_sold", "units_returned", "deliveries", "revenue", "payout", "acquiring", "logistics",
                  "storage", "acceptance", "penalties", "deductions", "additional_payments", "ads", "cogs", "tax",
                  "cost_missing_units"):
            setattr(total, f, getattr(total, f) + getattr(ln, f))
    missing = sorted(ln.nm_id for ln in lines if ln.cost_missing_units > 0 and ln.nm_id is not None)
    return PnlResult(lines=lines, unallocated=unallocated, total=total, skus_without_cost=missing)


def abc_classes(values: Mapping[int, int], a: float = 0.8, b: float = 0.95) -> dict[int, str]:
    """Classic ABC: sort by value desc; the item that crosses the A (B) boundary still belongs to A (B).
    Items with value <= 0 are C."""
    positive = sorted(((k, v) for k, v in values.items() if v > 0), key=lambda kv: -kv[1])
    total = sum(v for _, v in positive)
    out: dict[int, str] = {k: "C" for k, v in values.items() if v <= 0}
    cum = 0.0
    for k, v in positive:
        share_before = cum / total if total else 1
        out[k] = "A" if share_before < a else ("B" if share_before < b else "C")
        cum += v
    return out
