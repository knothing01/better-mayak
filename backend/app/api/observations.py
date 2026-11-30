"""Ingest of observed data: prices the user types in (source=manual) and, if a browser companion is ever added,
automatic observations (source=extension). The server itself cannot read live WB prices (see DATA_SOURCES.md)."""

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter
from sqlalchemy import exists, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.analytics.positions import normalize_query
from app.config import get_settings
from app.deps import SessionDep, UserDep
from app.models import SOURCE_EXTENSION, SOURCE_MANUAL, Keyword, SearchObservation, Snapshot
from app.schemas import ObservationResult, ProductObservationsIn, SearchObservationIn
from app.tracker.service import get_or_create_product

router = APIRouter(prefix="/api/v1/observations", tags=["observations"])

WB_STOCK_CAP = 100  # WB caps public stock at 100 since Sept 2025 (DATA_SOURCES.md)
CLOCK_SKEW = timedelta(minutes=5)


def _fresh(ts: datetime, now: datetime) -> bool:
    ts = ts if ts.tzinfo else ts.replace(tzinfo=UTC)
    return now - timedelta(hours=get_settings().observation_max_age_hours) <= ts <= now + CLOCK_SKEW


@router.post("/products", response_model=ObservationResult)
def ingest_products(body: ProductObservationsIn, user: UserDep, session: SessionDep) -> ObservationResult:
    now = datetime.now(UTC)
    accepted = ignored = 0
    for o in body.items:
        if not _fresh(o.observed_at, now):
            ignored += 1
            continue
        product = get_or_create_product(session, o.marketplace, o.external_id)
        # Fill metadata only if the server hasn't fetched it (server data is authoritative).
        if product.meta_updated_at is None:
            product.name = product.name or o.name
            product.brand = product.brand or o.brand
            product.seller_name = product.seller_name or o.seller_name
        ts = o.observed_at.astimezone(UTC).replace(minute=0, second=0, microsecond=0)  # 1 snapshot/hour
        res = session.execute(
            pg_insert(Snapshot).values(
                product_id=product.id, ts=ts, source=SOURCE_MANUAL if o.source == "manual" else SOURCE_EXTENSION,
                price_minor=o.price_minor, wallet_price_minor=o.wallet_price_minor,
                old_price_minor=o.old_price_minor, currency=o.currency or ("RUB" if o.price_minor else None),
                rating=o.rating, review_count=o.review_count, stock_visible=o.stock_visible,
                stock_capped=(o.stock_visible >= WB_STOCK_CAP) if o.stock_visible is not None else None,
                dest=o.dest, observer_user_id=user.id,
            ).on_conflict_do_nothing().returning(Snapshot.product_id)
        )
        if res.scalar() is not None:  # rowcount is unreliable for ON CONFLICT DO NOTHING
            accepted += 1
        else:
            ignored += 1
    session.commit()
    return ObservationResult(accepted=accepted, ignored=ignored)


@router.post("/search", response_model=ObservationResult)
def ingest_search(body: SearchObservationIn, user: UserDep, session: SessionDep) -> ObservationResult:
    """Stored only if somebody tracks this query: we don't collect users' unrelated searches."""
    now = datetime.now(UTC)
    norm = normalize_query(body.query)
    tracked = session.scalar(
        select(exists().where(Keyword.marketplace == body.marketplace, Keyword.query_norm == norm))
    )
    if not tracked or not _fresh(body.observed_at, now):
        return ObservationResult(accepted=0, ignored=len(body.items))
    session.add(SearchObservation(
        marketplace=body.marketplace, query_norm=norm, ts=body.observed_at.astimezone(UTC), dest=body.dest,
        max_position=max(i.position for i in body.items),
        items=[[i.external_id, i.position, i.is_ad] for i in sorted(body.items, key=lambda i: i.position)],
        observer_user_id=user.id,
    ))
    session.commit()
    return ObservationResult(accepted=len(body.items), ignored=0)
