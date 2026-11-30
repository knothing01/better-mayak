"""Celery app + scheduled jobs. Run: `celery -A app.worker worker -B` (beat embedded: run ONE such worker)."""

from datetime import timedelta
from typing import Any

from celery import Celery
from celery.schedules import crontab
from sqlalchemy import select

from app.config import get_settings
from app.db import get_sessionmaker
from app.logging_setup import setup_logging


def parse_cron(expr: str) -> crontab:
    parts = expr.split()
    if len(parts) != 5:
        raise ValueError(f"cron expression must have 5 fields, got {expr!r}")
    minute, hour, dom, month, dow = parts
    return crontab(minute=minute, hour=hour, day_of_month=dom, month_of_year=month, day_of_week=dow)


settings = get_settings()
setup_logging(settings.log_level)
celery_app = Celery("better_mayak", broker=settings.redis_url, backend=settings.redis_url)
celery_app.conf.update(
    timezone="UTC",
    enable_utc=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    worker_redirect_stdouts_level="INFO",
    result_expires=24 * 3600,
    beat_schedule={
        "daily-snapshots": {"task": "app.worker.daily_snapshots", "schedule": parse_cron(settings.tracker_cron)},
        "seller-sync": {"task": "app.worker.sync_all_sellers", "schedule": parse_cron(settings.seller_sync_cron)},
        "monitor": {"task": "app.worker.monitor_scraping", "schedule": parse_cron(settings.monitor_cron)},
        "calibrate": {"task": "app.worker.recalibrate_estimator", "schedule": crontab(minute=23, hour=5,
                                                                                         day_of_week=1)},
    },
)


@celery_app.task(name="app.worker.daily_snapshots")
def daily_snapshots() -> dict[str, Any]:
    from app.estimator.calibration import ensure_public_tracking
    from app.tracker.service import run_daily
    from app.wiring import build_wb_client

    with get_sessionmaker()() as s:
        ensure_public_tracking(s)  # consenting sellers' own SKUs are snapshotted too (for calibration)
    report = run_daily(get_sessionmaker(), build_wb_client(), timedelta(days=settings.tracker_meta_refresh_days),
                       include_consenting=True)
    return {**report.__dict__, "blocked_hosts": sorted(report.blocked_hosts)}


@celery_app.task(name="app.worker.sync_seller", acks_late=True, time_limit=3 * 3600)
def sync_seller(account_id: int) -> dict[str, Any]:
    from app.models import SellerAccount
    from app.seller.sync import sync_account
    from app.wiring import build_seller_api

    with get_sessionmaker()() as s:
        acc = s.get(SellerAccount, account_id)
        if acc is None or acc.is_demo:
            return {"skipped": True}
        api = build_seller_api(acc)
        return sync_account(s, acc, api, settings.seller_history_days, settings.wb_finance_period)


@celery_app.task(name="app.worker.sync_all_sellers")
def sync_all_sellers() -> int:
    from app.models import SellerAccount

    with get_sessionmaker()() as s:
        ids = list(s.scalars(select(SellerAccount.id).where(SellerAccount.is_demo.is_(False),
                                                            SellerAccount.status != "invalid_token")))
    for i in ids:
        sync_seller.delay(i)
    return len(ids)


@celery_app.task(name="app.worker.monitor_scraping")
def monitor_scraping() -> list[dict[str, Any]]:
    from app.monitoring import check_scraping

    with get_sessionmaker()() as s:
        return [{"source": h.source, "total": h.total, "ok": h.ok} for h in check_scraping(s, settings)]


@celery_app.task(name="app.worker.recalibrate_estimator")
def recalibrate_estimator() -> dict[str, int]:
    from app.estimator.calibration import recalibrate

    with get_sessionmaker()() as s:
        return recalibrate(s)
