"""Days of stock left and supply recommendation (pure).

Since Aug 2026 WB reports Russian stock mostly as one pool ("Склад WB РФ"), so the plan answers "how many"
per SKU, and splits by warehouse only where WB still reports warehouses separately (shares taken from where
orders were shipped from over the last 28 days).
"""

import math
from collections.abc import Mapping
from dataclasses import dataclass, field


@dataclass(frozen=True)
class WarehouseStock:
    warehouse: str
    quantity: int
    in_way_from_client: int = 0  # returns on the way back to the warehouse (will become sellable)


@dataclass
class WarehousePlan:
    warehouse: str
    quantity: int
    daily_demand: float
    days_left: float | None
    send: int


@dataclass
class SkuPlan:
    nm_id: int
    stock: int
    incoming_returns: int
    daily_demand: float
    days_left: float | None  # None = no demand (infinite)
    send: int  # recommended units to ship now
    status: str  # "out" | "critical" | "low" | "ok" | "overstock" | "no_demand"
    warehouses: list[WarehousePlan] = field(default_factory=list)


def _days_left(stock: float, daily: float) -> float | None:
    return round(stock / daily, 1) if daily > 0 else None


def plan_sku(nm_id: int, stocks: list[WarehouseStock], daily_demand: float, warehouse_shares: Mapping[str, float],
             target_days: int = 30, lead_days: int = 7, overstock_days: int = 120) -> SkuPlan:
    stock = sum(s.quantity for s in stocks)
    returns = sum(s.in_way_from_client for s in stocks)
    need_total = daily_demand * (target_days + lead_days)
    send = max(0, math.ceil(need_total - stock - returns)) if daily_demand > 0 else 0
    dl = _days_left(stock, daily_demand)
    if daily_demand <= 0:
        status = "no_demand"
    elif stock <= 0:
        status = "out"
    elif dl is not None and dl < lead_days:
        status = "critical"
    elif dl is not None and dl < target_days:
        status = "low"
    elif dl is not None and dl > overstock_days:
        status = "overstock"
    else:
        status = "ok"

    by_wh = {s.warehouse: s for s in stocks}
    names = sorted(set(by_wh) | {w for w, sh in warehouse_shares.items() if sh > 0})
    wplans: list[WarehousePlan] = []
    for w in names:
        share = warehouse_shares.get(w, 0.0)
        q = by_wh[w].quantity if w in by_wh else 0
        wd = daily_demand * share
        need = wd * (target_days + lead_days) - q
        wplans.append(WarehousePlan(warehouse=w, quantity=q, daily_demand=round(wd, 3),
                                    days_left=_days_left(q, wd), send=max(0, math.ceil(need))))
    # Per-warehouse sends cannot exceed the SKU-level need (returns/other stock cover the rest).
    wsum = sum(p.send for p in wplans)
    if wsum > send and wsum > 0:
        scale = send / wsum
        for p in wplans:
            p.send = math.floor(p.send * scale)
    return SkuPlan(nm_id=nm_id, stock=stock, incoming_returns=returns, daily_demand=round(daily_demand, 3),
                   days_left=dl, send=send, status=status, warehouses=sorted(wplans, key=lambda p: -p.send))


def warehouse_shares(order_counts: Mapping[str, int]) -> dict[str, float]:
    total = sum(order_counts.values())
    return {w: c / total for w, c in order_counts.items()} if total else {}
