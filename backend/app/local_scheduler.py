"""In-process snapshot scheduler for single-machine runs without Redis/Celery (REDIS_URL empty).

Every `snapshot_interval_hours` it snapshots every tracked product (same job as the Celery
`daily_snapshots` task). If the machine slept, the next check runs the job as soon as it wakes up; the gap
is spread evenly over the missed time by the analytics, so no day is double-counted.
"""

import threading
from datetime import UTC, datetime, timedelta

import structlog
from sqlalchemy import func, select

from app.config import get_settings
from app.db import get_sessionmaker
from app.models import ColorRatingSnapshot

log = structlog.get_logger(__name__)

CHECK_EVERY_S = 600


class LocalScheduler:
    def __init__(self) -> None:
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, name="local-scheduler", daemon=True)
        self._last_attempt: datetime | None = None

    def start(self) -> None:
        log.info("local_scheduler_started", interval_h=get_settings().snapshot_interval_hours)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _due(self, now: datetime) -> bool:
        interval = timedelta(hours=get_settings().snapshot_interval_hours)
        with get_sessionmaker()() as s:
            last_db = s.scalar(select(func.max(ColorRatingSnapshot.ts)))
        last = max((t for t in (last_db, self._last_attempt) if t is not None), default=None)
        return last is None or now - last >= interval

    def _loop(self) -> None:
        if self._stop.wait(30):  # let the API finish starting
            return
        while not self._stop.is_set():
            now = datetime.now(UTC)
            try:
                if self._due(now):
                    self._last_attempt = now
                    run_snapshots()
            except Exception as e:  # never kill the thread
                log.error("local_scheduler_failed", error=str(e))
            self._stop.wait(CHECK_EVERY_S)


def run_snapshots() -> None:
    from app.estimator.calibration import ensure_public_tracking
    from app.tracker.service import run_daily
    from app.wiring import build_wb_client

    s = get_settings()
    with get_sessionmaker()() as session:
        ensure_public_tracking(session)
    report = run_daily(get_sessionmaker(), build_wb_client(), timedelta(days=s.tracker_meta_refresh_days),
                       include_consenting=True)
    log.info("local_snapshots_done", products=report.products, ok=report.ok, failed=report.failed,
             aborted=report.aborted)
