from datetime import UTC, date, datetime, timedelta

import structlog
from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.analytics.reviews import daily_counts, range_stats, velocity_from_counts
from app.config import get_settings
from app.deps import SessionDep, UserDep, WbClientDep
from app.http.fetcher import Blocked, FetchFailed
from app.marketplaces.wb import urls
from app.marketplaces.wb.client import WbPublicClient
from app.models import MARKETPLACE_WB, Product, ReviewEvent, Snapshot, TrackedProduct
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
            ReviewEvent.product_id == product.id,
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
    """Paste an article or link: fetch public data now and return the product card."""
    nm = _parse_ref(body)
    product = get_or_create_product(session, MARKETPLACE_WB, nm)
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
        select(ReviewEvent.created_at).where(ReviewEvent.product_id == product.id, ReviewEvent.created_at >= since)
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
            ReviewEvent.product_id == product.id,
            ReviewEvent.created_at >= datetime.combine(start, datetime.min.time(), UTC),
            ReviewEvent.created_at < datetime.combine(end + timedelta(days=1), datetime.min.time(), UTC),
        )
    ).all()
    return ReviewStatsOut(**range_stats(list(created), start, end, product.reviews_covered_since).__dict__)
