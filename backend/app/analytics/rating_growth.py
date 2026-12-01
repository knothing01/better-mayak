"""Measured sales pace from the growth of rating counts ("оценки"), per colour and per card.

Every snapshot stores the rating count of each colour of a card. Between two snapshots a colour gained
Δ ratings; spread evenly over that interval, the gains add up to ratings per Moscow calendar day.

  buyouts/day = ratings/day ÷ rate,  rate ∈ [rate_low, rate_high] (share of buyers who rate)

Unlike the review-list method this counts star-only ratings too (no written-share extrapolation) and is not
limited by WB's ~1000-review list, so it works for hits as well as small products. It needs time: one
snapshot gives nothing, a few days give a rough pace, a week or more gives a stable one.

Negative steps (WB removed ratings) count as zero.
"""

import math
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from itertools import pairwise

Z = 1.645
MSK = timedelta(hours=3)
MIN_DAY_COVERAGE = 0.9  # a day is shown only if snapshots cover ≥ 90% of it
STABLE_DAYS = 7.0  # from this span on the measured pace replaces the review-list estimate


@dataclass(frozen=True)
class GrowthDay:
    day: date  # Moscow calendar day
    ratings: float
    units_low: float
    units_mid: float
    units_high: float


@dataclass(frozen=True)
class Measured:
    since: datetime
    until: datetime
    days: float
    snapshots: int
    ratings: int
    ratings_per_day: float
    units_per_day_low: float
    units_per_day_mid: float
    units_per_day_high: float
    units_30d_low: int
    units_30d_mid: int
    units_30d_high: int
    revenue_30d_low_minor: int | None
    revenue_30d_mid_minor: int | None
    revenue_30d_high_minor: int | None
    stable: bool
    series: list[GrowthDay]


def _range(n: float, rate_lo: float, rate_hi: float) -> tuple[float, float, float]:
    lo_n = max(0.0, n - Z * math.sqrt(n))
    hi_n = n + Z * math.sqrt(n) + 1.0
    return lo_n / rate_hi, n / math.sqrt(rate_lo * rate_hi), hi_n / rate_lo


def _msk_day_start(d: date) -> datetime:
    return datetime.combine(d, datetime.min.time(), UTC) - MSK


def measure(rows: Iterable[tuple[int, datetime, int]], now: datetime, rate_lo: float, rate_hi: float,
            price_minor: int | None, horizon_days: int = 30, max_days: int = 90) -> Measured | None:
    """rows: (nm_id, ts, rating_count) for the colours in scope (one colour, or all colours of a card)."""
    per_nm: dict[int, list[tuple[datetime, int]]] = defaultdict(list)
    for nm, ts, cnt in rows:
        per_nm[nm].append((ts.astimezone(UTC), int(cnt)))
    intervals: list[tuple[datetime, datetime, int]] = []
    stamps: set[datetime] = set()
    for pts in per_nm.values():
        pts.sort()
        stamps.update(t for t, _ in pts)
        for (t0, c0), (t1, c1) in pairwise(pts):
            if t1 > t0:
                intervals.append((t0, t1, max(0, c1 - c0)))
    if not intervals:
        return None

    # --- pace over the last `horizon_days` (or less, if tracking is younger) ---
    until = max(t1 for _, t1, _ in intervals)
    w_start = max(min(t0 for t0, _, _ in intervals), until - timedelta(days=horizon_days))
    gained = 0.0
    for t0, t1, d in intervals:
        a, b = max(t0, w_start), min(t1, until)
        if b > a:
            gained += d * (b - a).total_seconds() / (t1 - t0).total_seconds()
    days = (until - w_start).total_seconds() / 86400
    if days < 0.25:
        return None
    lo, mid, hi = (x / days for x in _range(gained, rate_lo, rate_hi))
    u30 = (math.floor(lo * 30), round(mid * 30), math.ceil(hi * 30))

    def rev(u: int) -> int | None:
        return u * price_minor if price_minor else None

    # --- per Moscow day, only days the snapshots fully cover (today is never complete) ---
    by_day: dict[date, float] = defaultdict(float)
    cover: dict[date, float] = defaultdict(float)
    n_colors = len(per_nm)
    first_day = (min(t0 for t0, _, _ in intervals) + MSK).date()
    today = (now.astimezone(UTC) + MSK).date()
    start_day = max(first_day, today - timedelta(days=max_days))
    for t0, t1, d in intervals:
        span = (t1 - t0).total_seconds()
        day = max((t0 + MSK).date(), start_day)
        while day <= (t1 + MSK).date():
            d0, d1 = _msk_day_start(day), _msk_day_start(day + timedelta(days=1))
            ov = (min(t1, d1) - max(t0, d0)).total_seconds()
            if ov > 0:
                by_day[day] += d * ov / span
                cover[day] += ov / 86400 / n_colors
            day += timedelta(days=1)
    series: list[GrowthDay] = []
    for day in sorted(by_day):
        if day >= today or cover[day] < MIN_DAY_COVERAGE:
            continue
        n = by_day[day]
        d_lo, d_mid, d_hi = _range(n, rate_lo, rate_hi)
        series.append(GrowthDay(day=day, ratings=round(n, 1), units_low=round(d_lo, 1), units_mid=round(d_mid, 1),
                                units_high=round(d_hi, 1)))

    return Measured(
        since=w_start, until=until, days=round(days, 2), snapshots=len(stamps), ratings=round(gained),
        ratings_per_day=round(gained / days, 2), units_per_day_low=round(lo, 1), units_per_day_mid=round(mid, 1),
        units_per_day_high=round(hi, 1), units_30d_low=u30[0], units_30d_mid=u30[1], units_30d_high=u30[2],
        revenue_30d_low_minor=rev(u30[0]), revenue_30d_mid_minor=rev(u30[1]), revenue_30d_high_minor=rev(u30[2]),
        stable=days >= STABLE_DAYS, series=series,
    )
