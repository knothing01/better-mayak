"""Database models.

Money is integer minor units (kopecks) + ISO currency code. Time is timestamptz (UTC).
`snapshots` and `fetch_log` become TimescaleDB hypertables when the extension is available
(see alembic/versions/0001_initial.py); otherwise they are plain tables with composite indexes.
"""

from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Identity,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

MARKETPLACE_WB = "wb"


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(100))
    # Phase 4: explicit opt-in to share anonymized, aggregated store data for model training.
    data_sharing_consent: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    data_sharing_consent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Product(Base):
    __tablename__ = "products"
    __table_args__ = (UniqueConstraint("marketplace", "external_id", name="uq_product_mp_ext"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    marketplace: Mapped[str] = mapped_column(String(16))
    external_id: Mapped[str] = mapped_column(String(32))  # WB nmId
    group_id: Mapped[str | None] = mapped_column(String(32))  # WB imtId (reviews are shared per imt)
    name: Mapped[str | None] = mapped_column(Text)
    brand: Mapped[str | None] = mapped_column(Text)
    subject: Mapped[str | None] = mapped_column(Text)  # category (WB subj_name)
    subject_root: Mapped[str | None] = mapped_column(Text)
    vendor_code: Mapped[str | None] = mapped_column(Text)
    seller_id: Mapped[str | None] = mapped_column(String(32))
    seller_name: Mapped[str | None] = mapped_column(Text)
    seller_inn: Mapped[str | None] = mapped_column(String(16))
    meta_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    price_backfilled: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    # Review timeline coverage: we hold every review of this nm created at/after this moment.
    reviews_covered_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reviews_fetched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class TrackedProduct(Base):
    __tablename__ = "tracked_products"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


SOURCE_SERVER = "server"  # our tracker (static public files)
SOURCE_EXTENSION = "extension"  # observed by a user's browser
SOURCE_BACKFILL = "backfill"  # WB price-history.json (weekly, frozen since 2026-09-20)


class Snapshot(Base):
    """One observation of a product at a point in time. Fields not observed are NULL."""

    __tablename__ = "snapshots"
    __table_args__ = (Index("ix_snapshots_ts", "ts"),)

    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), primary_key=True)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    source: Mapped[str] = mapped_column(String(16), primary_key=True)
    price_minor: Mapped[int | None] = mapped_column(BigInteger)  # what the buyer pays (without wallet)
    wallet_price_minor: Mapped[int | None] = mapped_column(BigInteger)  # with WB Wallet discount
    old_price_minor: Mapped[int | None] = mapped_column(BigInteger)  # crossed-out price
    currency: Mapped[str | None] = mapped_column(String(3))
    rating: Mapped[float | None] = mapped_column(Float)
    review_count: Mapped[int | None] = mapped_column(Integer)
    stock_visible: Mapped[int | None] = mapped_column(Integer)  # public value, capped by WB
    stock_capped: Mapped[bool | None] = mapped_column(Boolean)  # True => real stock is >= stock_visible
    dest: Mapped[int | None] = mapped_column(BigInteger)  # WB delivery region of the observation
    observer_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class ReviewEvent(Base):
    """A public review (date + stars only; no text/author is stored)."""

    __tablename__ = "review_events"

    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), primary_key=True)
    review_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    stars: Mapped[int | None] = mapped_column(Integer)


class Keyword(Base):
    __tablename__ = "keywords"
    __table_args__ = (UniqueConstraint("user_id", "marketplace", "query_norm", name="uq_keyword_user_q"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    marketplace: Mapped[str] = mapped_column(String(16))
    query: Mapped[str] = mapped_column(Text)
    query_norm: Mapped[str] = mapped_column(Text, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SearchObservation(Base):
    """Ordered search results seen by a browser for a tracked query. items = [[ext_id, pos, is_ad], ...]."""

    __tablename__ = "search_observations"
    __table_args__ = (Index("ix_searchobs_q_ts", "marketplace", "query_norm", "ts"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    marketplace: Mapped[str] = mapped_column(String(16))
    query_norm: Mapped[str] = mapped_column(Text)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    dest: Mapped[int | None] = mapped_column(BigInteger)
    max_position: Mapped[int] = mapped_column(Integer)  # deepest position covered by this observation
    items: Mapped[list[Any]] = mapped_column(JSONB)
    observer_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class FetchLog(Base):
    """Every outbound request to a marketplace, for success-rate monitoring (Phase 6)."""

    __tablename__ = "fetch_log"

    __table_args__ = (Index("ix_fetch_log_source_ts", "source", "ts"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True, server_default=func.now())
    source: Mapped[str] = mapped_column(String(64))  # e.g. "wb.card", "wb.feedbacks"
    host: Mapped[str] = mapped_column(String(128))
    ok: Mapped[bool] = mapped_column(Boolean)
    status: Mapped[int | None] = mapped_column(Integer)
    error: Mapped[str | None] = mapped_column(Text)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
