from datetime import UTC, datetime, timedelta

import httpx
import pytest
import respx
from sqlalchemy import select

from app.db import get_sessionmaker
from app.models import Product, ReviewEvent, Snapshot, TrackedProduct, User
from app.tracker.service import get_or_create_product, run_daily
from app.worker import parse_cron
from tests.conftest import NM, mock_wb_product

NOW = datetime(2026, 11, 30, 3, 17, tzinfo=UTC)


def _seed(session, nms: list[int], tracked: list[int]) -> None:
    u = User(email="u@example.com", password_hash="x")
    session.add(u)
    session.flush()
    for nm in nms:
        p = get_or_create_product(session, "wb", str(nm))
        if nm in tracked:
            session.add(TrackedProduct(user_id=u.id, product_id=p.id))
    session.commit()


def test_run_daily_snapshots_only_tracked(session, make_wb_client, wb_mock: respx.MockRouter) -> None:
    mock_wb_product(wb_mock)
    _seed(session, [NM, 16001948], tracked=[NM])
    report = run_daily(get_sessionmaker(), make_wb_client(), timedelta(days=7), now=lambda: NOW)
    assert (report.products, report.ok, report.failed, report.aborted) == (1, 1, 0, False)

    p = session.scalar(select(Product).where(Product.external_id == str(NM)))
    assert p.group_id == "4238618362" and p.seller_name == 'ООО "ТВОЕ"' and p.price_backfilled is True
    snap = session.scalars(select(Snapshot)).one()
    assert (snap.source, snap.rating, snap.review_count, snap.price_minor) == ("server", 5.0, 10, None)
    assert len(session.scalars(select(ReviewEvent)).all()) == 2

    # Next day: metadata is fresh (no card/sellers refetch), a new snapshot is added.
    before = wb_mock.calls.call_count
    run_daily(get_sessionmaker(), make_wb_client(), timedelta(days=7), now=lambda: NOW + timedelta(days=1))
    assert wb_mock.calls.call_count - before == 1  # only feedbacks
    assert len(session.scalars(select(Snapshot)).all()) == 2


def test_run_daily_stops_when_blocked(session, make_wb_client, wb_mock: respx.MockRouter) -> None:
    route = wb_mock.get(url__regex=r".*geobasket\.ru/.*").mock(return_value=httpx.Response(403))
    _seed(session, [NM, 16001948, 16001949], tracked=[NM, 16001948, 16001949])
    report = run_daily(get_sessionmaker(), make_wb_client(), timedelta(days=7), now=lambda: NOW)
    assert report.aborted is True and report.ok == 0
    assert route.call_count == 3  # first product, one call per mirror; then the run stops
    assert len(report.blocked_hosts) == 1


def test_run_daily_product_not_found_continues(session, make_wb_client, wb_mock: respx.MockRouter) -> None:
    mock_wb_product(wb_mock)
    wb_mock.get(url__regex=r".*/16001948/info/ru/card\.json").mock(return_value=httpx.Response(404))
    _seed(session, [16001948, NM], tracked=[16001948, NM])
    report = run_daily(get_sessionmaker(), make_wb_client(), timedelta(days=7), now=lambda: NOW)
    assert (report.not_found, report.ok, report.aborted) == (1, 1, False)


@pytest.mark.parametrize(("expr", "ok"), [("17 3 * * *", True), ("0 */6 * * 1-5", True), ("* * *", False)])
def test_parse_cron(expr: str, ok: bool) -> None:
    if ok:
        parse_cron(expr)
    else:
        with pytest.raises(ValueError):
            parse_cron(expr)


def test_run_daily_skips_products_tracked_only_by_demo(session, make_wb_client, wb_mock: respx.MockRouter) -> None:
    route = wb_mock.get(url__regex=r".*").mock(return_value=httpx.Response(404))
    demo = User(email="demo@example.com", password_hash="x", is_demo=True)
    session.add(demo)
    session.flush()
    p = get_or_create_product(session, "wb", "900000000001")
    session.add(TrackedProduct(user_id=demo.id, product_id=p.id))
    session.commit()
    report = run_daily(get_sessionmaker(), make_wb_client(), timedelta(days=7), now=lambda: NOW)
    assert report.products == 0 and route.call_count == 0
