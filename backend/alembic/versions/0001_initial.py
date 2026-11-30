"""initial schema

Revision ID: 0001
Revises:
Create Date: 2026-11-30
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def _timescale_available() -> bool:
    bind = op.get_bind()
    return bool(
        bind.execute(sa.text("SELECT 1 FROM pg_available_extensions WHERE name = 'timescaledb'")).scalar()
    )


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("email", sa.String(320), nullable=False),
        sa.Column("password_hash", sa.String(100), nullable=False),
        sa.Column("data_sharing_consent", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("data_sharing_consent_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)

    op.create_table(
        "products",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("marketplace", sa.String(16), nullable=False),
        sa.Column("external_id", sa.String(32), nullable=False),
        sa.Column("group_id", sa.String(32)),
        sa.Column("name", sa.Text()),
        sa.Column("brand", sa.Text()),
        sa.Column("subject", sa.Text()),
        sa.Column("subject_root", sa.Text()),
        sa.Column("vendor_code", sa.Text()),
        sa.Column("seller_id", sa.String(32)),
        sa.Column("seller_name", sa.Text()),
        sa.Column("seller_inn", sa.String(16)),
        sa.Column("meta_updated_at", sa.DateTime(timezone=True)),
        sa.Column("price_backfilled", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("reviews_covered_since", sa.DateTime(timezone=True)),
        sa.Column("reviews_fetched_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("marketplace", "external_id", name="uq_product_mp_ext"),
    )

    op.create_table(
        "tracked_products",
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column(
            "product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_tracked_products_product_id", "tracked_products", ["product_id"])

    op.create_table(
        "snapshots",
        sa.Column(
            "product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column("ts", sa.DateTime(timezone=True), primary_key=True),
        sa.Column("source", sa.String(16), primary_key=True),
        sa.Column("price_minor", sa.BigInteger()),
        sa.Column("wallet_price_minor", sa.BigInteger()),
        sa.Column("old_price_minor", sa.BigInteger()),
        sa.Column("currency", sa.String(3)),
        sa.Column("rating", sa.Float()),
        sa.Column("review_count", sa.Integer()),
        sa.Column("stock_visible", sa.Integer()),
        sa.Column("stock_capped", sa.Boolean()),
        sa.Column("dest", sa.BigInteger()),
        sa.Column("observer_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL")),
    )

    op.create_index("ix_snapshots_ts", "snapshots", ["ts"])

    op.create_table(
        "review_events",
        sa.Column(
            "product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column("review_id", sa.String(64), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("stars", sa.Integer()),
    )
    op.create_index("ix_review_events_created_at", "review_events", ["created_at"])

    op.create_table(
        "keywords",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("marketplace", sa.String(16), nullable=False),
        sa.Column("query", sa.Text(), nullable=False),
        sa.Column("query_norm", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("user_id", "marketplace", "query_norm", name="uq_keyword_user_q"),
    )
    op.create_index("ix_keywords_user_id", "keywords", ["user_id"])
    op.create_index("ix_keywords_query_norm", "keywords", ["query_norm"])

    op.create_table(
        "search_observations",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("marketplace", sa.String(16), nullable=False),
        sa.Column("query_norm", sa.Text(), nullable=False),
        sa.Column("ts", sa.DateTime(timezone=True), nullable=False),
        sa.Column("dest", sa.BigInteger()),
        sa.Column("max_position", sa.Integer(), nullable=False),
        sa.Column("items", postgresql.JSONB(), nullable=False),
        sa.Column("observer_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL")),
    )
    op.create_index("ix_searchobs_q_ts", "search_observations", ["marketplace", "query_norm", "ts"])

    op.create_table(
        "fetch_log",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("ts", sa.DateTime(timezone=True), server_default=sa.func.now(), primary_key=True),
        sa.Column("source", sa.String(64), nullable=False),
        sa.Column("host", sa.String(128), nullable=False),
        sa.Column("ok", sa.Boolean(), nullable=False),
        sa.Column("status", sa.Integer()),
        sa.Column("error", sa.Text()),
        sa.Column("latency_ms", sa.Integer()),
    )
    op.create_index("ix_fetch_log_source_ts", "fetch_log", ["source", "ts"])

    # Time-series tables: hypertables when TimescaleDB is installed, plain indexed tables otherwise.
    if _timescale_available():
        op.execute("CREATE EXTENSION IF NOT EXISTS timescaledb")
        op.execute("SELECT create_hypertable('snapshots', 'ts', migrate_data => true)")
        op.execute("SELECT create_hypertable('fetch_log', 'ts', migrate_data => true)")


def downgrade() -> None:
    for t in (
        "fetch_log",
        "search_observations",
        "keywords",
        "review_events",
        "snapshots",
        "tracked_products",
        "products",
        "users",
    ):
        op.drop_table(t)
