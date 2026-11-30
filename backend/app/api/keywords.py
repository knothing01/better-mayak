from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import delete, func, select

from app.analytics.positions import Observation, daily_best_positions, normalize_query
from app.config import get_settings
from app.deps import SessionDep, UserDep
from app.models import Keyword, Product, SearchObservation, TrackedProduct
from app.schemas import KeywordIn, KeywordOut, KeywordPositionsOut, PositionPointOut, ProductPositionsOut

router = APIRouter(prefix="/api/v1/keywords", tags=["keywords"])


@router.get("", response_model=list[KeywordOut])
def list_keywords(user: UserDep, session: SessionDep) -> list[Keyword]:
    return list(session.scalars(select(Keyword).where(Keyword.user_id == user.id).order_by(Keyword.id)))


@router.post("", response_model=KeywordOut, status_code=status.HTTP_201_CREATED)
def add_keyword(body: KeywordIn, user: UserDep, session: SessionDep) -> Keyword:
    norm = normalize_query(body.query)
    if not norm:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "empty_query")
    existing = session.scalar(
        select(Keyword).where(Keyword.user_id == user.id, Keyword.marketplace == body.marketplace,
                              Keyword.query_norm == norm)
    )
    if existing:
        return existing
    n = session.scalar(select(func.count()).select_from(Keyword).where(Keyword.user_id == user.id)) or 0
    if n >= get_settings().max_keywords_per_user:
        raise HTTPException(status.HTTP_409_CONFLICT, "keyword_limit_reached")
    kw = Keyword(user_id=user.id, marketplace=body.marketplace, query=body.query.strip(), query_norm=norm)
    session.add(kw)
    session.commit()
    return kw


@router.delete("/{keyword_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_keyword(keyword_id: int, user: UserDep, session: SessionDep) -> None:
    session.execute(delete(Keyword).where(Keyword.id == keyword_id, Keyword.user_id == user.id))
    session.commit()


@router.get("/{keyword_id}/positions", response_model=KeywordPositionsOut)
def positions(keyword_id: int, user: UserDep, session: SessionDep,
              days: int = Query(30, ge=1, le=365)) -> KeywordPositionsOut:
    kw = session.scalar(select(Keyword).where(Keyword.id == keyword_id, Keyword.user_id == user.id))
    if kw is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "keyword_not_found")
    since = datetime.now(UTC) - timedelta(days=days)
    obs = [
        Observation(ts=o.ts, max_position=o.max_position, items=o.items)
        for o in session.scalars(
            select(SearchObservation).where(
                SearchObservation.marketplace == kw.marketplace,
                SearchObservation.query_norm == kw.query_norm,
                SearchObservation.ts >= since,
            ).order_by(SearchObservation.ts)
        )
    ]
    products = session.scalars(
        select(Product).join(TrackedProduct, TrackedProduct.product_id == Product.id)
        .where(TrackedProduct.user_id == user.id, Product.marketplace == kw.marketplace)
        .order_by(Product.id)
    ).all()
    return KeywordPositionsOut(
        keyword_id=kw.id, query=kw.query,
        products=[
            ProductPositionsOut(
                product_id=p.id, external_id=p.external_id,
                points=[PositionPointOut(date=d.date, position=d.position, depth=d.depth, is_ad=d.is_ad)
                        for d in daily_best_positions(obs, p.external_id)],
            )
            for p in products
        ],
    )
