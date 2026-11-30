"""Calibrates the estimator on real data: for SKUs of sellers who explicitly consented (users.data_sharing_consent),
compare their true buyouts (seller API) with the growth of the public rating count over the same window.
Only aggregated per-category rates are stored; no seller-identifying data leaves the seller's own rows."""

import statistics
from collections import defaultdict
from datetime import UTC, datetime, timedelta

import structlog
from sqlalchemy import and_, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.models import MARKETPLACE_WB, EstimatorCalibration, Product, SellerAccount, SellerSale, Snapshot, User
from app.tracker.service import get_or_create_product

log = structlog.get_logger(__name__)

MIN_BUYOUTS = 20
MIN_SKUS = 5
MIN_SPAN_DAYS = 14


def consenting_nm_ids(session: Session) -> list[int]:
    since = datetime.now(UTC) - timedelta(days=90)
    rows = session.execute(
        select(SellerSale.nm_id).distinct()
        .join(SellerAccount, SellerAccount.id == SellerSale.account_id)
        .join(User, User.id == SellerAccount.user_id)
        .where(User.data_sharing_consent.is_(True), SellerAccount.is_demo.is_(False), SellerSale.date >= since)
    ).scalars()
    return sorted(set(rows))


def ensure_public_tracking(session: Session) -> int:
    """Consenting sellers' own SKUs get public daily snapshots (needed to measure rating growth)."""
    ids = consenting_nm_ids(session)
    for nm in ids:
        get_or_create_product(session, MARKETPLACE_WB, str(nm))
    session.commit()
    return len(ids)


def measure_rates(session: Session, now: datetime | None = None) -> dict[str, list[float]]:
    now = now or datetime.now(UTC)
    since = now - timedelta(days=90)
    rates: dict[str, list[float]] = defaultdict(list)
    for nm in consenting_nm_ids(session):
        p = session.scalar(select(Product).where(Product.marketplace == MARKETPLACE_WB,
                                                 Product.external_id == str(nm)))
        if p is None or not p.subject_root:
            continue
        snaps = session.execute(
            select(Snapshot.ts, Snapshot.review_count)
            .where(Snapshot.product_id == p.id, Snapshot.review_count.is_not(None), Snapshot.ts >= since)
            .order_by(Snapshot.ts)
        ).all()
        if len(snaps) < 2 or (snaps[-1][0] - snaps[0][0]).days < MIN_SPAN_DAYS:
            continue
        t0, c0 = snaps[0]
        t1, c1 = snaps[-1]
        sold = session.scalar(
            select(func.count()).select_from(SellerSale).join(SellerAccount, SellerAccount.id == SellerSale.account_id)
            .join(User, User.id == SellerAccount.user_id)
            .where(and_(SellerSale.nm_id == nm, SellerSale.is_return.is_(False), SellerSale.date >= t0,
                        SellerSale.date <= t1, User.data_sharing_consent.is_(True)))
        ) or 0
        returned = session.scalar(
            select(func.count()).select_from(SellerSale).join(SellerAccount, SellerAccount.id == SellerSale.account_id)
            .join(User, User.id == SellerAccount.user_id)
            .where(and_(SellerSale.nm_id == nm, SellerSale.is_return.is_(True), SellerSale.date >= t0,
                        SellerSale.date <= t1, User.data_sharing_consent.is_(True)))
        ) or 0
        buyouts = sold - returned
        if buyouts >= MIN_BUYOUTS and c1 is not None and c0 is not None and c1 >= c0:
            rates[p.subject_root].append((c1 - c0) / buyouts)
    return rates


def recalibrate(session: Session) -> dict[str, int]:
    out: dict[str, int] = {}
    for subject_root, vals in measure_rates(session).items():
        if len(vals) < MIN_SKUS:
            continue
        q = statistics.quantiles(sorted(vals), n=10)
        lo, hi = max(0.005, q[1]), min(0.5, q[7])  # 20th..80th percentile
        session.execute(
            pg_insert(EstimatorCalibration).values(
                subject_root=subject_root, rate_low=lo, rate_high=max(hi, lo * 1.1),
                rate_median=statistics.median(vals), n_skus=len(vals), updated_at=datetime.now(UTC),
            ).on_conflict_do_update(index_elements=["subject_root"], set_={
                "rate_low": lo, "rate_high": max(hi, lo * 1.1), "rate_median": statistics.median(vals),
                "n_skus": len(vals), "updated_at": datetime.now(UTC)})
        )
        out[subject_root] = len(vals)
    session.commit()
    log.info("estimator_recalibrated", categories=out)
    return out


def load_calibration(session: Session) -> dict[str, tuple[float, float, int]]:
    return {c.subject_root: (c.rate_low, c.rate_high, c.n_skus)
            for c in session.scalars(select(EstimatorCalibration))}
