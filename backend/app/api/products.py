from dataclasses import asdict
from datetime import UTC, date, datetime, timedelta
from typing import Any

import structlog
from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.analytics.product_analysis import analyze
from app.analytics.rating_growth import measure
from app.analytics.reviews import daily_counts, range_stats, velocity_from_counts
from app.config import get_settings
from app.deps import SessionDep, UserDep, WbClientDep
from app.estimator.base import EstimateInput, get_estimator
from app.estimator.calibration import load_calibration
from app.estimator.heuristic import HeuristicV0
from app.http.fetcher import Blocked, FetchFailed
from app.marketplaces.wb import urls
from app.marketplaces.wb.client import WbPublicClient
from app.models import MARKETPLACE_WB, ColorRatingSnapshot, Product, ReviewEvent, Snapshot, TrackedProduct
from app.schemas import (
    DailyCountOut,
    HistoryOut,
    LatestValues,
    PricePointOut,
    ProductOut,
    ProductRef,
    RatingPointOut,
    ReviewStatsOut,
)
from app.tracker.service import ProductNotFound, get_or_create_product, refresh_product

log = structlog.get_logger(__name__)
router = APIRouter(prefix="/api/v1", tags=["products"])

LOOKUP_FRESHNESS = timedelta(hours=6)


def nm_reviews(product: Product) -> Any:
    """Reviews of this colour only (the table also holds the other colours of the card)."""
    return (ReviewEvent.product_id == product.id) & (
        (ReviewEvent.nm_id == int(product.external_id)) | ReviewEvent.nm_id.is_(None)
    )


def _parse_ref(ref: ProductRef) -> str:
    try:
        return str(urls.parse_nm(ref.ref))
    except urls.InvalidProductRef:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_product_ref") from None


def _latest(session: Session, product_id: int) -> LatestValues:
    price = session.scalar(
        select(Snapshot).where(Snapshot.product_id == product_id, Snapshot.price_minor.is_not(None))
        .order_by(Snapshot.ts.desc()).limit(1)
    )
    rating = session.scalar(
        select(Snapshot).where(Snapshot.product_id == product_id, Snapshot.review_count.is_not(None))
        .order_by(Snapshot.ts.desc()).limit(1)
    )
    stock = session.scalar(
        select(Snapshot).where(Snapshot.product_id == product_id, Snapshot.stock_visible.is_not(None))
        .order_by(Snapshot.ts.desc()).limit(1)
    )
    return LatestValues(
        price_minor=price.price_minor if price else None,
        wallet_price_minor=price.wallet_price_minor if price else None,
        old_price_minor=price.old_price_minor if price else None,
        currency=price.currency if price else None,
        price_observed_at=price.ts if price else None,
        price_source=price.source if price else None,
        rating=rating.rating if rating else None,
        review_count=rating.review_count if rating else None,
        rating_observed_at=rating.ts if rating else None,
        stock_visible=stock.stock_visible if stock else None,
        stock_capped=stock.stock_capped if stock else None,
    )


def product_out(session: Session, product: Product, user_id: int, today: date | None = None) -> ProductOut:
    today = today or datetime.now(UTC).date()
    start = today - timedelta(days=29)
    created = list(session.scalars(
        select(ReviewEvent.created_at).where(
            nm_reviews(product),
            ReviewEvent.created_at >= datetime.combine(start, datetime.min.time(), UTC),
        )
    ))
    stats = range_stats(created, start, today, product.reviews_covered_since) if product.reviews_fetched_at else None
    counts = session.execute(
        select(Snapshot.ts, Snapshot.review_count).where(
            Snapshot.product_id == product.id, Snapshot.review_count.is_not(None),
            Snapshot.ts >= datetime.combine(start, datetime.min.time(), UTC),
        )
    ).all()
    tracked = session.scalar(
        select(func.count()).select_from(TrackedProduct)
        .where(TrackedProduct.user_id == user_id, TrackedProduct.product_id == product.id)
    )
    return ProductOut(
        id=product.id, marketplace=product.marketplace, external_id=product.external_id,
        url=urls.product_page_url(int(product.external_id)),
        name=product.name, brand=product.brand, subject=product.subject, subject_root=product.subject_root,
        vendor_code=product.vendor_code, seller_id=product.seller_id, seller_name=product.seller_name,
        seller_inn=product.seller_inn, tracked=bool(tracked), latest=_latest(session, product.id),
        reviews_last_30d=ReviewStatsOut(**stats.__dict__) if stats else None,
        review_velocity_per_day=velocity_from_counts([(t, c) for t, c in counts if c is not None]),
    )


def _fetch_public(session: Session, client: WbPublicClient, product: Product) -> None:
    now = datetime.now(UTC)
    if product.reviews_fetched_at and now - product.reviews_fetched_at < LOOKUP_FRESHNESS:
        return
    meta_age = timedelta(days=get_settings().tracker_meta_refresh_days)
    try:
        refresh_product(session, client, product, now, meta_age)
        session.commit()
    except ProductNotFound:
        session.rollback()
        raise HTTPException(status.HTTP_404_NOT_FOUND, "product_not_found") from None
    except (Blocked, FetchFailed) as e:
        session.rollback()
        log.warning("lookup_fetch_failed", product_id=product.id, error=str(e))
        if product.meta_updated_at is None:  # nothing to show at all
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "marketplace_unavailable") from None


@router.post("/lookup", response_model=ProductOut)
def lookup(body: ProductRef, user: UserDep, session: SessionDep, client: WbClientDep) -> ProductOut:
    """Paste an article or link: fetch public data now and return the product card.

    The product is also tracked (if the user is under the limit), so it gets snapshotted every few hours and
    the measured per-day sales build up from the first lookup on."""
    nm = _parse_ref(body)
    product = get_or_create_product(session, MARKETPLACE_WB, nm)
    n = session.scalar(select(func.count()).select_from(TrackedProduct).where(TrackedProduct.user_id == user.id))
    if (n or 0) < get_settings().max_tracked_per_user:
        session.execute(
            pg_insert(TrackedProduct).values(user_id=user.id, product_id=product.id).on_conflict_do_nothing()
        )
    session.commit()
    _fetch_public(session, client, product)
    return product_out(session, product, user.id)


@router.get("/products", response_model=list[ProductOut])
def list_tracked(user: UserDep, session: SessionDep) -> list[ProductOut]:
    products = session.scalars(
        select(Product).join(TrackedProduct, TrackedProduct.product_id == Product.id)
        .where(TrackedProduct.user_id == user.id).order_by(TrackedProduct.created_at.desc())
    ).all()
    return [product_out(session, p, user.id) for p in products]


@router.post("/products", response_model=ProductOut, status_code=status.HTTP_201_CREATED)
def track(body: ProductRef, user: UserDep, session: SessionDep, client: WbClientDep) -> ProductOut:
    nm = _parse_ref(body)
    n = session.scalar(select(func.count()).select_from(TrackedProduct).where(TrackedProduct.user_id == user.id))
    if (n or 0) >= get_settings().max_tracked_per_user:
        raise HTTPException(status.HTTP_409_CONFLICT, "tracking_limit_reached")
    product = get_or_create_product(session, MARKETPLACE_WB, nm)
    session.execute(
        pg_insert(TrackedProduct).values(user_id=user.id, product_id=product.id).on_conflict_do_nothing()
    )
    session.commit()
    _fetch_public(session, client, product)
    return product_out(session, product, user.id)


def _get_product(session: Session, product_id: int) -> Product:
    p = session.get(Product, product_id)
    if p is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "product_not_found")
    return p


@router.get("/products/{product_id}", response_model=ProductOut)
def get_product(product_id: int, user: UserDep, session: SessionDep) -> ProductOut:
    return product_out(session, _get_product(session, product_id), user.id)


@router.delete("/products/{product_id}", status_code=status.HTTP_204_NO_CONTENT)
def untrack(product_id: int, user: UserDep, session: SessionDep) -> None:
    session.execute(
        delete(TrackedProduct).where(TrackedProduct.user_id == user.id, TrackedProduct.product_id == product_id)
    )
    session.commit()


@router.get("/products/{product_id}/history", response_model=HistoryOut)
def history(product_id: int, user: UserDep, session: SessionDep,
            days: int = Query(90, ge=1, le=730)) -> HistoryOut:
    product = _get_product(session, product_id)
    today = datetime.now(UTC).date()
    start = today - timedelta(days=days - 1)
    since = datetime.combine(start, datetime.min.time(), UTC)
    snaps = session.scalars(
        select(Snapshot).where(Snapshot.product_id == product.id, Snapshot.ts >= since).order_by(Snapshot.ts)
    ).all()
    created = session.scalars(
        select(ReviewEvent.created_at).where(nm_reviews(product), ReviewEvent.created_at >= since)
    ).all()
    covered = product.reviews_covered_since
    # Only report daily review counts for days we fully cover; earlier days would be misleading zeros.
    rd_start = max(start, covered.date()) if covered else None
    reviews_daily = (
        [DailyCountOut(date=d, count=c) for d, c in daily_counts(created, rd_start, today).items()]
        if rd_start else []
    )
    return HistoryOut(
        product_id=product.id,
        prices=[PricePointOut(ts=s.ts, source=s.source, price_minor=s.price_minor,
                              wallet_price_minor=s.wallet_price_minor, old_price_minor=s.old_price_minor,
                              currency=s.currency) for s in snaps if s.price_minor is not None],
        ratings=[RatingPointOut(ts=s.ts, source=s.source, rating=s.rating, review_count=s.review_count)
                 for s in snaps if s.review_count is not None],
        reviews_daily=reviews_daily,
        reviews_covered_from=covered.date() if covered else None,
    )


@router.get("/products/{product_id}/reviews", response_model=ReviewStatsOut)
def review_stats(product_id: int, user: UserDep, session: SessionDep,
                 start: date = Query(...), end: date = Query(...)) -> ReviewStatsOut:
    if end < start or (end - start).days > 730:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_range")
    product = _get_product(session, product_id)
    created = session.scalars(
        select(ReviewEvent.created_at).where(
            nm_reviews(product),
            ReviewEvent.created_at >= datetime.combine(start, datetime.min.time(), UTC),
            ReviewEvent.created_at < datetime.combine(end + timedelta(days=1), datetime.min.time(), UTC),
        )
    ).all()
    return ReviewStatsOut(**range_stats(list(created), start, end, product.reviews_covered_since).__dict__)


class EstimateOut(BaseModel):
    product_id: int
    start: date
    end: date
    units_low: int
    units_mid: int
    units_high: int
    revenue_low_minor: int | None
    revenue_mid_minor: int | None
    revenue_high_minor: int | None
    currency: str | None
    confidence: str
    is_lower_bound: bool
    is_estimate: bool = True
    method: str
    estimator: str
    basis: dict[str, Any]
    warnings: list[str]


def _rating_delta(session: Session, product_id: int, start: date, end: date) -> int | None:
    """Growth of the public rating count over [start, end] if we have snapshots within 2 days of both ends."""
    tol = timedelta(days=2)
    lo = datetime.combine(start, datetime.min.time(), UTC)
    hi = datetime.combine(end + timedelta(days=1), datetime.min.time(), UTC)
    first = session.execute(
        select(Snapshot.ts, Snapshot.review_count).where(
            Snapshot.product_id == product_id, Snapshot.review_count.is_not(None),
            Snapshot.ts >= lo - tol, Snapshot.ts <= lo + tol).order_by(Snapshot.ts).limit(1)
    ).first()
    last = session.execute(
        select(Snapshot.ts, Snapshot.review_count).where(
            Snapshot.product_id == product_id, Snapshot.review_count.is_not(None),
            Snapshot.ts >= hi - tol, Snapshot.ts <= hi + tol).order_by(Snapshot.ts.desc()).limit(1)
    ).first()
    if not first or not last or last[0] <= first[0] or first[1] is None or last[1] is None:
        return None
    return int(last[1]) - int(first[1])


@router.get("/products/{product_id}/estimate", response_model=EstimateOut)
def estimate(product_id: int, user: UserDep, session: SessionDep, start: date = Query(...), end: date = Query(...),
             price_minor: int | None = Query(None, ge=1, le=10**11)) -> EstimateOut:
    """Estimated buyouts (выкупы) and revenue of ANY product for a period. Always a range; never exact."""
    if end < start or (end - start).days > 365:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_range")
    product = _get_product(session, product_id)
    lo = datetime.combine(start, datetime.min.time(), UTC)
    hi = datetime.combine(end + timedelta(days=1), datetime.min.time(), UTC)
    written = session.scalar(
        select(func.count()).select_from(ReviewEvent).where(
            nm_reviews(product), ReviewEvent.created_at >= lo, ReviewEvent.created_at < hi)
    ) or 0
    covered = product.reviews_covered_since
    price_source = "user" if price_minor else None
    currency = "RUB"
    if price_minor is None:
        latest = _latest(session, product.id)
        if latest.price_minor:
            price_minor, currency = latest.price_minor, latest.currency or "RUB"
            seen = latest.price_observed_at.date().isoformat() if latest.price_observed_at else ""
            price_source = f"{latest.price_source}:{seen}"
    inp = EstimateInput(
        start=start, end=end, subject_root=product.subject_root, written_reviews=int(written),
        reviews_complete=covered is not None and covered.date() <= start,
        written_share=product.written_review_share, rating_delta=_rating_delta(session, product.id, start, end),
        price_minor=price_minor, price_source=price_source,
    )
    est_name = get_settings().estimator
    estimator = (HeuristicV0(load_calibration(session)) if est_name == "heuristic_v0" else get_estimator(est_name))
    e = estimator.estimate(inp)
    return EstimateOut(product_id=product.id, start=start, end=end, units_low=e.units_low, units_mid=e.units_mid,
                       units_high=e.units_high, revenue_low_minor=e.revenue_low_minor,
                       revenue_mid_minor=e.revenue_mid_minor, revenue_high_minor=e.revenue_high_minor,
                       currency=currency if price_minor else None, confidence=e.confidence,
                       is_lower_bound=e.is_lower_bound, method=e.method, estimator=e.estimator,
                       basis=dict(e.basis), warnings=e.warnings)


@router.get("/products/{product_id}/analysis")
def analysis(product_id: int, user: UserDep, session: SessionDep,
             price_minor: int | None = Query(None, ge=1, le=10**11)) -> dict[str, Any]:
    """Instant analysis of any product: estimated sales pace (this colour and whole card), sales over time,
    rating structure. Every sales number is an ESTIMATE with a range."""
    product = _get_product(session, product_id)
    nm_dates = list(session.scalars(select(ReviewEvent.created_at).where(nm_reviews(product))))
    card_dates = list(session.scalars(select(ReviewEvent.created_at).where(ReviewEvent.product_id == product.id)))
    latest = _latest(session, product.id)
    price_source = "user" if price_minor else None
    if price_minor is None and latest.price_minor:
        price_minor = latest.price_minor
        seen = latest.price_observed_at.date().isoformat() if latest.price_observed_at else ""
        price_source = f"{latest.price_source}:{seen}"
    rate_lo, rate_hi, rate_src = HeuristicV0(load_calibration(session)).rates(product.subject_root)
    now = datetime.now(UTC)
    a = analyze(nm_dates, card_dates, product.reviews_covered_since, now,
                product.written_review_share, rate_lo, rate_hi, rate_src, price_minor)
    growth_rows: list[tuple[int, datetime, int]] = []
    if product.group_id:
        growth_rows = [
            (r.nm_id, r.ts, r.rating_count)
            for r in session.execute(
                select(ColorRatingSnapshot.nm_id, ColorRatingSnapshot.ts, ColorRatingSnapshot.rating_count).where(
                    ColorRatingSnapshot.group_id == str(product.group_id),
                    ColorRatingSnapshot.ts >= now - timedelta(days=120),
                )
            )
        ]
    nm_id = int(product.external_id)
    m_nm = measure([r for r in growth_rows if r[0] == nm_id], now, rate_lo, rate_hi, price_minor)
    m_card = measure(growth_rows, now, rate_lo, rate_hi, price_minor)
    first = min((r[1] for r in growth_rows), default=None)
    return {
        "product": product_out(session, product, user.id).model_dump(),
        "is_estimate": True,
        "estimator": "heuristic_v0",
        "price_minor": price_minor,
        "price_source": price_source,
        "rating_distribution": product.rating_distribution,
        "group_rating_count": product.group_rating_count,
        "group_size": product.group_size,
        "tracked": bool(session.scalar(select(func.count()).select_from(TrackedProduct).where(
            TrackedProduct.user_id == user.id, TrackedProduct.product_id == product.id))),
        "measured_since": first,
        "measured": {"nm": asdict(m_nm) if m_nm else None, "card": asdict(m_card) if m_card else None},
        **asdict(a),
    }
