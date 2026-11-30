"""Business-logic tests: P&L math, ABC, forecast, supply plan, estimator."""

from datetime import date, timedelta

import pytest

from app.analytics import forecast as fc
from app.analytics.pnl import FinRow, abc_classes, compute_pnl
from app.analytics.supply import WarehouseStock, plan_sku, warehouse_shares
from app.estimator.base import EstimateInput, get_estimator
from app.estimator.heuristic import HeuristicV0

D = date(2026, 11, 10)


def row(nm, doc="Продажа", qty=1, retail=100_000, for_pay=80_000, **kw):
    base = dict(nm_id=nm, rr_date=D, sale_date=D, doc_type=doc, quantity=qty, retail_amount=retail, for_pay=for_pay,
                acquiring=1_500 if doc else 0, logistics=0, rebill_logistics=0, storage=0, acceptance=0, penalty=0,
                deduction=0, additional_payment=0)
    base.update(kw)
    return FinRow(**base)


def test_pnl_sale_return_logistics_ads_cost_tax() -> None:
    rows = [
        row(1, qty=2, retail=200_000, for_pay=160_000),                      # 2 sold for 2000 ₽, payout 1600 ₽
        row(1, doc="Возврат", qty=1, retail=100_000, for_pay=80_000),        # 1 returned
        row(1, doc="", qty=0, retail=0, for_pay=0, logistics=15_000, delivery_count=3),  # 3 deliveries × 50 ₽
        row(None, doc="", qty=0, retail=0, for_pay=0, storage=30_000, penalty=5_000),     # account-level
        row(2, qty=1, retail=50_000, for_pay=40_000),
    ]
    costs = {1: 30_000}  # 300 ₽ per unit; nm 2 has no cost
    res = compute_pnl(rows, ad_spend={1: 10_000}, cost_of=lambda nm, d: costs.get(nm), tax_percent=6)
    l1 = next(x for x in res.lines if x.nm_id == 1)
    assert (l1.units_sold, l1.units_returned, l1.units_net) == (2, 1, 1)
    assert l1.revenue == 100_000 and l1.payout == 80_000 and l1.wb_fee == 20_000
    assert l1.logistics == 15_000 and l1.ads == 10_000
    assert l1.cogs == 30_000  # 2 sold − 1 returned, at 300 ₽
    assert l1.tax == 6_000
    assert l1.profit == 80_000 - 15_000 - 10_000 - 30_000 - 6_000 == 19_000
    r = l1.ratios()
    assert r["margin"] == 0.19 and r["roi"] == round(19_000 / 30_000, 4)
    assert r["logistics_per_unit"] == 5_000 and r["wb_fee_share"] == 0.2

    assert res.unallocated.storage == 30_000 and res.unallocated.penalties == 5_000
    assert res.skus_without_cost == [2]
    l2 = next(x for x in res.lines if x.nm_id == 2)
    assert l2.cost_missing_units == 1 and l2.ratios()["roi"] is None
    # Totals include unallocated costs; nothing is lost or double counted.
    assert res.total.profit == l1.profit + l2.profit + res.unallocated.profit
    assert res.total.revenue == 150_000


def test_pnl_cost_history_uses_cost_at_sale_date() -> None:
    hist = {(1, D - timedelta(days=1)): 10_000, (1, D): 20_000}

    def cost_of(nm, d):
        return hist.get((nm, d))

    res = compute_pnl([row(1, sale_date=D - timedelta(days=1)), row(1)], {}, cost_of)
    assert res.lines[0].cogs == 30_000


def test_abc_boundaries() -> None:
    vals = {1: 50, 2: 30, 3: 10, 4: 6, 5: 4, 6: 0, 7: -5}
    c = abc_classes(vals)
    # cumulative before item: 1:0%, 2:50%, 3:80% -> B, 4:90% -> B, 5:96% -> C
    assert c == {1: "A", 2: "A", 3: "B", 4: "B", 5: "C", 6: "C", 7: "C"}
    assert abc_classes({}) == {}


def _weekly_series(weeks: int, base: float = 10.0, weekend_boost: float = 2.0):
    start = date(2026, 8, 3)  # Monday
    out = []
    for i in range(weeks * 7):
        d = start + timedelta(days=i)
        out.append((d, base * (weekend_boost if d.weekday() >= 5 else 1.0)))
    return out


def test_forecast_recovers_weekly_pattern_and_backtest_is_good() -> None:
    s = _weekly_series(10)
    f = fc.forecast(s, 7)
    by_wd = {d.weekday(): v for d, v in f.daily}
    assert by_wd[5] > by_wd[2] * 1.5  # weekend higher
    assert sum(v for _, v in f.daily) == pytest.approx(sum(v for _, v in s[-7:]), rel=0.15)
    bt = fc.backtest(s)
    assert bt is not None and bt.wape is not None and bt.wape < 0.15
    assert bt.naive_wape is not None and bt.wape <= bt.naive_wape


def test_forecast_edge_cases() -> None:
    assert fc.backtest(_weekly_series(2)) is None  # too short
    zero = [(date(2026, 1, 1) + timedelta(days=i), 0.0) for i in range(60)]
    f = fc.forecast(zero, 5)
    assert all(v == 0 for _, v in f.daily)
    assert fc.backtest(zero).wape is None
    assert fc.forecast([], 3).level == 0


def test_supply_plan_statuses_and_amounts() -> None:
    p = plan_sku(1, [WarehouseStock("Склад WB РФ", 50, 5)], daily_demand=10, warehouse_shares={"Склад WB РФ": 1.0},
                 target_days=30, lead_days=7)
    assert p.days_left == 5.0 and p.status == "critical"
    assert p.send == 10 * 37 - 50 - 5  # 315
    assert p.warehouses[0].send <= p.send

    assert plan_sku(2, [], 3, {}).status == "out"
    assert plan_sku(3, [WarehouseStock("A", 100)], 0, {}).status == "no_demand"
    assert plan_sku(4, [WarehouseStock("A", 1000)], 2, {"A": 1}).status == "overstock"
    ok = plan_sku(5, [WarehouseStock("A", 400)], 10, {"A": 1})
    assert ok.status == "ok" and ok.send == 0


def test_supply_split_by_warehouse_shares() -> None:
    shares = warehouse_shares({"Казань": 30, "Склад WB РФ": 70})
    p = plan_sku(1, [WarehouseStock("Казань", 0), WarehouseStock("Склад WB РФ", 0)], 10, shares, 30, 0)
    sends = {w.warehouse: w.send for w in p.warehouses}
    assert p.send == 300 and sends == {"Склад WB РФ": 210, "Казань": 90}
    assert warehouse_shares({}) == {}


def _inp(**kw):
    base = dict(start=date(2026, 11, 1), end=date(2026, 11, 30), subject_root="Одежда", written_reviews=30,
                reviews_complete=True, written_share=0.3, rating_delta=None, price_minor=50_000, price_source="user")
    base.update(kw)
    return EstimateInput(**base)


def test_estimator_range_and_labels() -> None:
    e = get_estimator("heuristic_v0").estimate(_inp())
    # 30 written / 0.3 = 100 ratings; rate 2%..10% -> roughly 800..5600 buyouts
    assert e.basis["ratings_in_period"] == 100.0
    assert e.units_low < e.units_mid < e.units_high
    assert 700 <= e.units_low <= 1000 and 5000 <= e.units_high <= 6500
    assert e.revenue_mid_minor == e.units_mid * 50_000
    assert e.confidence == "low"  # v0 without calibration never claims more
    assert e.is_lower_bound is False and e.method == "written_reviews"


def test_estimator_prefers_rating_growth_and_flags_gaps() -> None:
    est = HeuristicV0()
    e = est.estimate(_inp(rating_delta=200))
    assert e.method == "rating_count_growth" and e.basis["ratings_in_period"] == 200
    gap = est.estimate(_inp(reviews_complete=False, price_minor=None))
    assert gap.is_lower_bound and "period_not_fully_covered" in gap.warnings
    assert gap.revenue_mid_minor is None and "no_price" in gap.warnings
    unknown = est.estimate(_inp(written_share=None))
    assert "written_share_unknown" in unknown.warnings
    zero = est.estimate(_inp(written_reviews=0))
    assert zero.units_low == 0 and zero.units_high > 0  # zero reviews ≠ zero sales; range stays honest


def test_estimator_calibration_raises_confidence() -> None:
    est = HeuristicV0({"Одежда": (0.04, 0.06, 12)})
    e = est.estimate(_inp())
    assert e.basis["rate_source"] == "calibrated:12" and e.confidence == "medium"
    assert e.units_high / max(e.units_low, 1) < 3  # narrower than the default range
    with pytest.raises(KeyError):
        get_estimator("nope")
