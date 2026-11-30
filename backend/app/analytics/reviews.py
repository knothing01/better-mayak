"""Review-based signals (pure functions, unit-tested). Review velocity feeds the Phase 4 sales estimator."""

from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta


@dataclass(frozen=True)
class ReviewRangeStats:
    start: date
    end: date  # inclusive
    days: int
    reviews: int
    per_day: float
    complete: bool  # False => our review timeline does not cover the whole range; numbers are a lower bound
    covered_from: date | None


def daily_counts(created: Iterable[datetime], start: date, end: date) -> dict[date, int]:
    """Number of reviews per calendar day (UTC) in [start, end], zero-filled."""
    c = Counter(d.date() for d in created if start <= d.date() <= end)
    out: dict[date, int] = {}
    day = start
    while day <= end:
        out[day] = c.get(day, 0)
        day += timedelta(days=1)
    return out


def range_stats(created: Sequence[datetime], start: date, end: date,
                covered_since: datetime | None) -> ReviewRangeStats:
    """Reviews in [start, end]. `covered_since` = earliest moment from which we hold every review."""
    if end < start:
        raise ValueError("end < start")
    days = (end - start).days + 1
    n = sum(1 for d in created if start <= d.date() <= end)
    complete = covered_since is not None and covered_since.date() <= start
    return ReviewRangeStats(
        start=start, end=end, days=days, reviews=n, per_day=round(n / days, 3), complete=complete,
        covered_from=covered_since.date() if covered_since else None,
    )


def velocity_from_counts(points: Sequence[tuple[datetime, int]], min_span_hours: float = 20) -> float | None:
    """Reviews/day from a series of (ts, total review count) snapshots: (last - first) / span.

    Robust to missing days. Returns None when the span is too short. Negative deltas (WB removed
    reviews) are clamped to 0: velocity cannot be negative.
    """
    pts = sorted((p for p in points if p[1] is not None), key=lambda p: p[0])
    if len(pts) < 2:
        return None
    (t0, c0), (t1, c1) = pts[0], pts[-1]
    span_days = (t1 - t0).total_seconds() / 86400
    if span_days * 24 < min_span_hours:
        return None
    return round(max(0, c1 - c0) / span_days, 3)


def merge_coverage(prev_since: datetime | None, prev_fetched_at: datetime | None,
                   oldest_in_fetch: datetime | None, list_truncated: bool, fetched_at: datetime,
                   product_epoch: datetime) -> datetime | None:
    """Update 'we hold every review since X' after fetching the latest-reviews list.

    - Not truncated: WB returned all reviews of the product => covered since the beginning (`product_epoch`).
    - Truncated: this fetch covers [oldest_in_fetch, fetched_at]. If it overlaps the previous coverage
      window (oldest_in_fetch <= prev_fetched_at), coverage extends back to prev_since; otherwise there is
      a gap and coverage restarts at oldest_in_fetch.
    """
    if not list_truncated:
        return product_epoch
    if oldest_in_fetch is None:
        return prev_since
    if prev_since is not None and prev_fetched_at is not None and oldest_in_fetch <= prev_fetched_at:
        return min(prev_since, oldest_in_fetch)
    return oldest_in_fetch
