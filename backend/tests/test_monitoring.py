from datetime import UTC, datetime, timedelta

from app.config import Settings
from app.models import FetchLog
from app.monitoring import check_scraping, source_health


def test_alert_when_success_rate_below_threshold(session) -> None:
    now = datetime.now(UTC)
    for i in range(20):  # wb.card: 15/20 ok = 75% -> alert
        session.add(FetchLog(ts=now - timedelta(minutes=i), source="wb.card", host="h", ok=i >= 5, status=200))
    for i in range(20):  # wb.feedbacks: 100% ok
        session.add(FetchLog(ts=now - timedelta(minutes=i), source="wb.feedbacks", host="h", ok=True, status=200))
    for i in range(5):  # too few requests to judge
        session.add(FetchLog(ts=now, source="wb.sellers", host="h", ok=False, status=403))
    session.add(FetchLog(ts=now - timedelta(days=2), source="wb.feedbacks", host="h", ok=False, status=403))
    session.commit()

    health = {h.source: (h.ok, h.total) for h in source_health(session, now - timedelta(hours=24))}
    assert health == {"wb.card": (15, 20), "wb.feedbacks": (20, 20), "wb.sellers": (0, 5)}

    sent: list[str] = []
    bad = check_scraping(session, Settings(), now=now, send=lambda s, text: sent.append(text) or True)
    assert [b.source for b in bad] == ["wb.card"]
    assert len(sent) == 1 and "wb.card: 15/20 (75%)" in sent[0]


def test_no_alert_when_healthy(session) -> None:
    sent: list[str] = []
    assert check_scraping(session, Settings(), send=lambda s, t: sent.append(t) or True) == []
    assert sent == []
