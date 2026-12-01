from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.analytics.rating_growth import measure

NOW = datetime(2026, 12, 1, 18, 0, tzinfo=UTC)
RATE = (0.05, 0.20)


def _rows(nm: int, per_day: float, days: int, every_h: int = 6, start_count: int = 1000):
    t0 = NOW - timedelta(days=days)
    n = days * 24 // every_h
    return [(nm, t0 + timedelta(hours=every_h * i), start_count + round(per_day * every_h * i / 24)) for i in range(n + 1)]


def test_no_measurement_from_one_snapshot() -> None:
    assert measure([(1, NOW, 500)], NOW, *RATE, None) is None
    assert measure([], NOW, *RATE, None) is None


def test_steady_growth_gives_pace_and_full_days() -> None:
    m = measure(_rows(1, 100, 10), NOW, *RATE, price_minor=50000)
    assert m is not None and m.stable and m.snapshots == 41
    assert m.ratings_per_day == pytest.approx(100, rel=0.01)
    assert m.units_per_day_mid == pytest.approx(100 / (0.05 * 0.20) ** 0.5, rel=0.01)
    assert m.units_per_day_low < m.units_per_day_mid < m.units_per_day_high
    assert m.revenue_30d_mid_minor == m.units_30d_mid * 50000
    # only whole Moscow days, never today; each ≈ 100 ratings
    today_msk = (NOW + timedelta(hours=3)).date()
    assert m.series and all(d.day < today_msk for d in m.series)
    assert 8 <= len(m.series) <= 10
    assert all(d.ratings == pytest.approx(100, abs=2) for d in m.series)


def test_card_sums_colours_and_colour_is_separate() -> None:
    rows = _rows(1, 30, 8) + _rows(2, 70, 8)
    card = measure(rows, NOW, *RATE, None)
    one = measure([r for r in rows if r[0] == 1], NOW, *RATE, None)
    assert card is not None and one is not None
    assert card.ratings_per_day == pytest.approx(100, rel=0.02)
    assert one.ratings_per_day == pytest.approx(30, rel=0.02)
    assert all(d.ratings == pytest.approx(100, abs=2) for d in card.series)


def test_removed_ratings_never_count_negative() -> None:
    rows = [(1, NOW - timedelta(days=2), 1000), (1, NOW - timedelta(days=1), 900), (1, NOW, 950)]
    m = measure(rows, NOW, *RATE, None)
    assert m is not None and m.ratings == 50 and not m.stable


def test_gap_while_machine_slept_is_spread_evenly() -> None:
    # snapshots at day 0 and day 3 only: 300 ratings over 3 days => 100/day, every covered day ≈ 100
    t0 = datetime(2026, 11, 27, 21, 0, tzinfo=UTC)  # = 00:00 Moscow
    rows = [(1, t0, 0), (1, t0 + timedelta(days=3), 300)]
    m = measure(rows, NOW, *RATE, None)
    assert m is not None and m.ratings_per_day == pytest.approx(100)
    assert [d.ratings for d in m.series] == [100.0, 100.0, 100.0]


def test_parser_reads_every_colour() -> None:
    from app.marketplaces.wb.parsers import parse_feedbacks
    from tests.conftest import load_fixture

    s = parse_feedbacks(load_fixture("wb/feedbacks_954457534.json"), 16001948)
    assert len(s.colors) == 7 and s.colors[16001948][0] == 11696 and s.colors[16274185][0] == 166445
    assert s.colors[16001948][1] is not None


def test_lookup_stores_colour_snapshots_and_analysis_reports_measured(
        client: TestClient, auth_headers, session, wb_mock) -> None:
    from app.models import ColorRatingSnapshot, Product
    from tests.conftest import NM, mock_wb_product

    mock_wb_product(wb_mock)
    pid = client.post("/api/v1/lookup", json={"ref": str(NM)}, headers=auth_headers).json()["id"]
    product = session.get(Product, pid)
    rows = session.query(ColorRatingSnapshot).filter_by(group_id=product.group_id).all()
    assert rows and {r.nm_id for r in rows} >= {NM}
    a = client.get(f"/api/v1/products/{pid}/analysis", headers=auth_headers).json()
    assert a["tracked"] is True and a["measured_since"] is not None
    assert a["measured"]["nm"] is None  # one snapshot: nothing measured yet

    # a week of earlier snapshots (+10 ratings/day for this colour) => measured pace appears
    now = datetime.now(UTC)
    first = min(r.rating_count for r in rows if r.nm_id == NM)
    for i in range(1, 31):  # 7.5 days
        session.add(ColorRatingSnapshot(nm_id=NM, ts=now - timedelta(hours=6 * i), group_id=product.group_id,
                                        rating_count=first - round(10 * 6 * i / 24)))
    session.commit()
    a = client.get(f"/api/v1/products/{pid}/analysis", headers=auth_headers).json()
    m = a["measured"]["nm"]
    assert m["stable"] and m["ratings_per_day"] == pytest.approx(10, rel=0.05)
    assert len(m["series"]) >= 6 and a["measured"]["card"] is not None


def test_local_scheduler_due_logic(session, monkeypatch) -> None:
    from app.local_scheduler import LocalScheduler
    from app.models import ColorRatingSnapshot

    sched = LocalScheduler()
    now = datetime.now(UTC)
    assert sched._due(now)  # nothing snapshotted yet
    session.add(ColorRatingSnapshot(nm_id=1, ts=now - timedelta(hours=1), group_id="9", rating_count=5))
    session.commit()
    assert not sched._due(now)
    assert sched._due(now + timedelta(hours=6))
    sched._last_attempt = now + timedelta(hours=5)  # a failed run is not retried in a tight loop
    assert not sched._due(now + timedelta(hours=6))
