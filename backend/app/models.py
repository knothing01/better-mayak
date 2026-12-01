"""Database models.

Money is integer minor units (kopecks) + ISO currency code. Time is timestamptz (UTC).
`snapshots` and `fetch_log` become TimescaleDB hypertables when the extension is available
(see alembic/versions/0001_initial.py); otherwise they are plain tables with composite indexes.
"""

from datetime import date as date_type
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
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
    # Tax rate applied to buyer revenue in P&L (e.g. 6 for УСН «доходы»). 0 = not applied.
    tax_percent: Mapped[float] = mapped_column(Float, default=0, server_default="0")
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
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
    # Share of ratings that come with a written review (feedbackCountWithText / feedbackCount, imt-level).
    written_review_share: Mapped[float | None] = mapped_column(Float)
    rating_distribution: Mapped[dict[str, int] | None] = mapped_column(JSONB)  # this nm: {"1": n, ..., "5": n}
    group_rating_count: Mapped[int | None] = mapped_column(Integer)  # whole card (all colours)
    group_size: Mapped[int | None] = mapped_column(Integer)  # number of colours (nmIds) in the card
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
SOURCE_MANUAL = "manual"  # typed in by the user (what they see on WB right now)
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


class ColorRatingSnapshot(Base):
    """Rating count of one colour (nmId) of a card at one moment. Taken for every colour at each snapshot.

    Ratings ("оценки") include star-only ratings, so their growth tracks sales more closely than the written
    review list. Daily growth ÷ share of buyers who rate = estimated buyouts per day (see analytics)."""

    __tablename__ = "color_rating_snapshots"
    __table_args__ = (Index("ix_color_rating_snapshots_group_ts", "group_id", "ts"),)

    nm_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    group_id: Mapped[str] = mapped_column(String(32))
    rating_count: Mapped[int] = mapped_column(Integer)
    rating: Mapped[float | None] = mapped_column(Float)


class ReviewEvent(Base):
    """A public review (date + stars only; no text/author is stored)."""

    __tablename__ = "review_events"

    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), primary_key=True)
    review_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    stars: Mapped[int | None] = mapped_column(Integer)
    # The colour (nmId) the review was written for. Reviews are shown per card (imt), so we keep the whole
    # card's reviews under this product and filter by nm_id for "this colour". NULL = legacy row (this nm).
    nm_id: Mapped[int | None] = mapped_column(BigInteger)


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


# ---- Phase 3: seller's own store (official WB API, token encrypted at rest) -------------------------


class SellerAccount(Base):
    __tablename__ = "seller_accounts"
    __table_args__ = (UniqueConstraint("user_id", "marketplace", name="uq_seller_user_mp"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    marketplace: Mapped[str] = mapped_column(String(16))
    token_encrypted: Mapped[str] = mapped_column(Text)  # Fernet; never logged, never returned by the API
    token_hint: Mapped[str] = mapped_column(String(16))  # "…abcd" so the user can recognise the key
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    status: Mapped[str] = mapped_column(String(16), default="pending", server_default="pending")
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    # Sync cursors (WB lastChangeDate, RFC3339) and per-dataset status
    orders_cursor: Mapped[str | None] = mapped_column(String(40))
    sales_cursor: Mapped[str | None] = mapped_column(String(40))
    sync_state: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SellerOrder(Base):
    """One ordered item (WB statistics /supplier/orders). Prices in kopecks."""

    __tablename__ = "seller_orders"
    __table_args__ = (Index("ix_seller_orders_acc_date", "account_id", "date"),)

    account_id: Mapped[int] = mapped_column(ForeignKey("seller_accounts.id", ondelete="CASCADE"), primary_key=True)
    srid: Mapped[str] = mapped_column(String(128), primary_key=True)
    date: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    nm_id: Mapped[int] = mapped_column(BigInteger, index=True)
    vendor_code: Mapped[str | None] = mapped_column(Text)
    warehouse: Mapped[str | None] = mapped_column(Text)
    region: Mapped[str | None] = mapped_column(Text)
    price_with_disc_minor: Mapped[int | None] = mapped_column(BigInteger)
    is_cancel: Mapped[bool] = mapped_column(Boolean, default=False)
    last_change: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SellerSale(Base):
    """One sale or return (WB statistics /supplier/sales). saleID starts with S (sale) or R (return)."""

    __tablename__ = "seller_sales"
    __table_args__ = (Index("ix_seller_sales_acc_date", "account_id", "date"),)

    account_id: Mapped[int] = mapped_column(ForeignKey("seller_accounts.id", ondelete="CASCADE"), primary_key=True)
    sale_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    srid: Mapped[str | None] = mapped_column(String(128))
    date: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    nm_id: Mapped[int] = mapped_column(BigInteger, index=True)
    warehouse: Mapped[str | None] = mapped_column(Text)
    is_return: Mapped[bool] = mapped_column(Boolean)
    price_with_disc_minor: Mapped[int | None] = mapped_column(BigInteger)
    for_pay_minor: Mapped[int | None] = mapped_column(BigInteger)
    last_change: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SellerStock(Base):
    """Daily stock snapshot per nm and warehouse (WB keeps no stock history, so we do)."""

    __tablename__ = "seller_stocks"

    account_id: Mapped[int] = mapped_column(ForeignKey("seller_accounts.id", ondelete="CASCADE"), primary_key=True)
    day: Mapped[date_type] = mapped_column(Date, primary_key=True)
    nm_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    warehouse: Mapped[str] = mapped_column(String(200), primary_key=True)
    quantity: Mapped[int] = mapped_column(Integer)
    in_way_to_client: Mapped[int | None] = mapped_column(Integer)
    in_way_from_client: Mapped[int | None] = mapped_column(Integer)


class FinanceRow(Base):
    """One row of the WB realization report (finance-api v1 sales-reports/detailed). Money in kopecks."""

    __tablename__ = "seller_finance_rows"
    __table_args__ = (Index("ix_fin_acc_rrdate", "account_id", "rr_date"),)

    account_id: Mapped[int] = mapped_column(ForeignKey("seller_accounts.id", ondelete="CASCADE"), primary_key=True)
    rrd_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    report_id: Mapped[int | None] = mapped_column(BigInteger)
    rr_date: Mapped[date_type] = mapped_column(Date)
    sale_dt: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    nm_id: Mapped[int | None] = mapped_column(BigInteger, index=True)
    vendor_code: Mapped[str | None] = mapped_column(Text)
    title: Mapped[str | None] = mapped_column(Text)
    subject: Mapped[str | None] = mapped_column(Text)
    brand: Mapped[str | None] = mapped_column(Text)
    doc_type: Mapped[str | None] = mapped_column(String(64))  # "Продажа" / "Возврат" / ""
    operation: Mapped[str | None] = mapped_column(String(200))  # sellerOperName: Продажа, Логистика, Хранение...
    office: Mapped[str | None] = mapped_column(Text)
    quantity: Mapped[int] = mapped_column(Integer, default=0)
    delivery_count: Mapped[int] = mapped_column(Integer, default=0)
    return_count: Mapped[int] = mapped_column(Integer, default=0)
    retail_price_with_disc_minor: Mapped[int] = mapped_column(BigInteger, default=0)
    retail_amount_minor: Mapped[int] = mapped_column(BigInteger, default=0)
    for_pay_minor: Mapped[int] = mapped_column(BigInteger, default=0)
    commission_percent: Mapped[float | None] = mapped_column(Float)
    acquiring_minor: Mapped[int] = mapped_column(BigInteger, default=0)
    logistics_minor: Mapped[int] = mapped_column(BigInteger, default=0)
    rebill_logistics_minor: Mapped[int] = mapped_column(BigInteger, default=0)
    storage_minor: Mapped[int] = mapped_column(BigInteger, default=0)
    acceptance_minor: Mapped[int] = mapped_column(BigInteger, default=0)
    penalty_minor: Mapped[int] = mapped_column(BigInteger, default=0)
    deduction_minor: Mapped[int] = mapped_column(BigInteger, default=0)
    additional_payment_minor: Mapped[int] = mapped_column(BigInteger, default=0)


class AdSpend(Base):
    """Advertising spend per day, campaign and nm (WB Promotion API fullstats)."""

    __tablename__ = "seller_ad_spend"

    account_id: Mapped[int] = mapped_column(ForeignKey("seller_accounts.id", ondelete="CASCADE"), primary_key=True)
    day: Mapped[date_type] = mapped_column(Date, primary_key=True)
    advert_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    nm_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    spend_minor: Mapped[int] = mapped_column(BigInteger)


class CostPrice(Base):
    """Seller-entered unit cost (себестоимость) per nm, effective from a date."""

    __tablename__ = "seller_cost_prices"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    nm_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    valid_from: Mapped[date_type] = mapped_column(Date, primary_key=True)
    cost_minor: Mapped[int] = mapped_column(BigInteger)


class EstimatorCalibration(Base):
    """Per-category share of buyers who rate, measured on consenting sellers' own SKUs (Phase 4)."""

    __tablename__ = "estimator_calibration"

    subject_root: Mapped[str] = mapped_column(Text, primary_key=True)
    rate_low: Mapped[float] = mapped_column(Float)
    rate_high: Mapped[float] = mapped_column(Float)
    rate_median: Mapped[float] = mapped_column(Float)
    n_skus: Mapped[int] = mapped_column(Integer)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
