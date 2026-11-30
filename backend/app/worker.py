"""Celery app + scheduled jobs. Run: `celery -A app.worker worker -B` (beat embedded for single-VPS setups)."""

from datetime import timedelta

from celery import Celery
from celery.schedules import crontab

from app.config import get_settings
from app.db import get_sessionmaker
from app.logging_setup import setup_logging
from app.wiring import build_wb_client


def parse_cron(expr: str) -> crontab:
    parts = expr.split()
    if len(parts) != 5:
        raise ValueError(f"TRACKER_CRON must have 5 fields, got {expr!r}")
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
    beat_schedule={
        "daily-snapshots": {"task": "app.worker.daily_snapshots", "schedule": parse_cron(settings.tracker_cron)},
    },
)


@celery_app.task(name="app.worker.daily_snapshots")
def daily_snapshots() -> dict[str, object]:
    from app.tracker.service import run_daily

    report = run_daily(get_sessionmaker(), build_wb_client(),
                       timedelta(days=settings.tracker_meta_refresh_days))
    return {**report.__dict__, "blocked_hosts": sorted(report.blocked_hosts)}
