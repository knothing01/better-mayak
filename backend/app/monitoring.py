"""Scraping health: if the share of successful public-data requests for a source drops below the threshold
(default 80%) over the last 24 h, WB probably changed something. Alert via log + optional Telegram bot."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import httpx
import structlog
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import FetchLog

log = structlog.get_logger(__name__)


@dataclass(frozen=True)
class SourceHealth:
    source: str
    total: int
    ok: int

    @property
    def rate(self) -> float:
        return self.ok / self.total if self.total else 1.0


def source_health(session: Session, since: datetime) -> list[SourceHealth]:
    rows = session.execute(
        select(FetchLog.source, func.count(), func.sum(case((FetchLog.ok.is_(True), 1), else_=0)))
        .where(FetchLog.ts >= since).group_by(FetchLog.source).order_by(FetchLog.source)
    ).all()
    return [SourceHealth(src, int(total), int(ok or 0)) for src, total, ok in rows]


def send_telegram(settings: Settings, text: str) -> bool:
    if not (settings.telegram_bot_token and settings.telegram_chat_id):
        return False
    try:
        r = httpx.post(f"https://api.telegram.org/bot{settings.telegram_bot_token}/sendMessage",
                       json={"chat_id": settings.telegram_chat_id, "text": text}, timeout=10)
        return r.status_code == 200
    except httpx.HTTPError as e:
        log.warning("telegram_send_failed", error=type(e).__name__)
        return False


def check_scraping(session: Session, settings: Settings, now: datetime | None = None,
                   send: Callable[[Settings, str], bool] = send_telegram) -> list[SourceHealth]:
    now = now or datetime.now(UTC)
    bad = [h for h in source_health(session, now - timedelta(hours=24))
           if h.total >= settings.monitor_min_requests and h.rate < settings.monitor_min_success_rate]
    for h in bad:
        log.error("scraping_success_rate_low", source=h.source, total=h.total, ok=h.ok, rate=round(h.rate, 3))
    if bad:
        lines = [f"⚠️ Better Mayak: доля успешных запросов < {settings.monitor_min_success_rate:.0%} за 24 ч"]
        lines += [f"• {h.source}: {h.ok}/{h.total} ({h.rate:.0%})" for h in bad]
        lines.append("Вероятно, WB что-то изменил. См. fetch_log и DATA_SOURCES.md.")
        send(settings, "\n".join(lines))
    return bad
