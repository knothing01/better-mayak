"""Tracker: turns public WB data into time series. Used by the daily job and by on-demand lookup."""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.analytics.reviews import merge_coverage
from app.http.fetcher import Blocked, FetchFailed
from app.marketplaces.wb.client import WbPublicClient
from app.models import (
    MARKETPLACE_WB,
    SOURCE_BACKFILL,
    SOURCE_SERVER,
    ColorRatingSnapshot,
    Product,
    ReviewEvent,
    Snapshot,
    TrackedProduct,
    User,
)

log = structlog.get_logger(__name__)

# Reviews created before this are "since the beginning" for coverage purposes.
EPOCH = datetime(2000, 1, 1, tzinfo=UTC)


class ProductNotFound(Exception):
    pass


def get_or_create_product(session: Session, marketplace: str, external_id: str) -> Product:
    p = session.scalar(
        select(Product).where(Product.marketplace == marketplace, Product.external_id == external_id)
    )
    if p is None:
        stmt = (
            pg_insert(Product)
            .values(marketplace=marketplace, external_id=external_id)
            .on_conflict_do_nothing(constraint="uq_product_mp_ext")
        )
        session.execute(stmt)
        p = session.scalar(
            select(Product).where(Product.marketplace == marketplace, Product.external_id == external_id)
        )
    assert p is not None
    return p


def refresh_metadata(session: Session, client: WbPublicClient, product: Product, now: datetime,
                     max_age: timedelta) -> None:
    if product.meta_updated_at and now - product.meta_updated_at < max_age and product.group_id:
        return
    nm = int(product.external_id)
    card = client.card(nm)
    if card is None:
        raise ProductNotFound(f"wb:{nm}")
    product.group_id = str(card.imt_id)
    product.name, product.subject, product.subject_root = card.name, card.subject, card.subject_root
    product.vendor_code = card.vendor_code
    if card.brand:
        product.brand = card.brand
    product.group_size = card.colors
    seller = client.seller(nm)
    if seller:
        product.seller_id, product.seller_name, product.seller_inn = seller.seller_id, seller.name, seller.inn
        if not product.brand and seller.trademark:
            product.brand = seller.trademark
    product.meta_updated_at = now


def snapshot_reviews(session: Session, client: WbPublicClient, product: Product, now: datetime) -> None:
    """Server snapshot: rating + review count (price is not available server-side) + review timeline."""
    if not product.group_id:
        return
    summary = client.reviews(int(product.group_id), int(product.external_id))
    if summary is None:
        return
    ts = now.replace(second=0, microsecond=0)
    session.execute(
        pg_insert(Snapshot)
        .values(product_id=product.id, ts=ts, source=SOURCE_SERVER, rating=summary.rating,
                review_count=summary.review_count)
        .on_conflict_do_nothing()
    )
    if summary.colors:
        session.execute(
            pg_insert(ColorRatingSnapshot)
            .values([
                {"nm_id": nm, "ts": ts, "group_id": str(product.group_id), "rating_count": cnt, "rating": mean}
                for nm, (cnt, mean) in summary.colors.items()
            ])
            .on_conflict_do_nothing()
        )
    if summary.group_reviews:
        session.execute(
            pg_insert(ReviewEvent)
            .values([
                {"product_id": product.id, "review_id": r.review_id, "created_at": r.created_at,
                 "stars": r.stars, "nm_id": r.nm_id}
                for r in summary.group_reviews
            ])
            .on_conflict_do_nothing()
        )
    # The list is chronological across ALL colours, so its oldest entry bounds coverage for every scope.
    oldest = min((r.created_at for r in summary.group_reviews), default=None)
    truncated = not summary.list_complete
    product.reviews_covered_since = merge_coverage(
        product.reviews_covered_since, product.reviews_fetched_at, oldest, truncated, now, EPOCH
    )
    product.reviews_fetched_at = now
    if summary.written_share is not None:
        product.written_review_share = summary.written_share
    product.group_rating_count = summary.group_count
    if summary.distribution is not None:
        product.rating_distribution = summary.distribution


def backfill_prices(session: Session, client: WbPublicClient, product: Product) -> None:
    """One-time import of WB's weekly price-history.json (frozen since 2026-09-20; see DATA_SOURCES.md)."""
    if product.price_backfilled:
        return
    points = client.price_history(int(product.external_id))
    if points:
        session.execute(
            pg_insert(Snapshot)
            .values([
                {"product_id": product.id, "ts": p.ts, "source": SOURCE_BACKFILL,
                 "price_minor": p.price_minor, "currency": p.currency}
                for p in points
            ])
            .on_conflict_do_nothing()
        )
    product.price_backfilled = True


def refresh_product(session: Session, client: WbPublicClient, product: Product, now: datetime,
                    meta_max_age: timedelta) -> None:
    refresh_metadata(session, client, product, now, meta_max_age)
    snapshot_reviews(session, client, product, now)
    try:
        backfill_prices(session, client, product)
    except FetchFailed as e:  # optional data; never fail the snapshot because of it
        log.warning("price_backfill_failed", product_id=product.id, error=str(e))


@dataclass
class RunReport:
    products: int = 0
    ok: int = 0
    failed: int = 0
    not_found: int = 0
    blocked_hosts: set[str] = field(default_factory=set)
    aborted: bool = False


def run_daily(session_factory: Callable[[], Session], client: WbPublicClient, meta_max_age: timedelta,
              now: Callable[[], datetime] = lambda: datetime.now(UTC), include_consenting: bool = False) -> RunReport:
    """Snapshot every product tracked by at least one user. One transaction per product.

    If a host blocks us, the run stops (the breaker would refuse the rest anyway) and the report says so;
    the Phase 6 monitor alerts on it.
    """
    report = RunReport()
    with session_factory() as s:
        # Demo accounts track synthetic products that do not exist on WB: never query WB for those.
        real_trackers = select(TrackedProduct.product_id).join(User, User.id == TrackedProduct.user_id).where(
            User.is_demo.is_(False))
        wanted: Any = Product.id.in_(real_trackers)
        if include_consenting:
            from app.estimator.calibration import consenting_nm_ids

            extra = [str(n) for n in consenting_nm_ids(s)]
            if extra:
                wanted = wanted | Product.external_id.in_(extra)
        q = select(Product.id).where(Product.marketplace == MARKETPLACE_WB).where(wanted).order_by(Product.id)
        ids = list(s.scalars(q))
    report.products = len(ids)
    for pid in ids:
        with session_factory() as s:
            product = s.get(Product, pid)
            if product is None:
                continue
            try:
                refresh_product(s, client, product, now(), meta_max_age)
                s.commit()
                report.ok += 1
            except ProductNotFound:
                s.rollback()
                report.not_found += 1
            except Blocked as e:
                s.rollback()
                report.failed += 1
                report.blocked_hosts.add(e.host)
                report.aborted = True
                log.error("tracker_blocked", host=e.host, status=e.status, reason=e.reason)
                break
            except FetchFailed as e:
                s.rollback()
                report.failed += 1
                log.warning("tracker_product_failed", product_id=pid, error=str(e))
    log.info("tracker_run_done", **{k: (sorted(v) if isinstance(v, set) else v)
                                    for k, v in report.__dict__.items()})
    return report
