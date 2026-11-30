"""Instant product analysis from public data: sales run-rate (estimate), sales over time, rating structure.

Why a run-rate: WB's public review list holds the latest ~1000 written reviews of the whole card. For a hit
product that is only a few days, for a small one it is its whole life. So we measure the pace over the window
we actually cover (≤ 30 days) and project it to 30 days, saying which window it came from.

Math (same as estimator v0):
  ratings/day  = written reviews/day ÷ written_share          (WB lists only written reviews)
  buyouts/day  = ratings/day ÷ rate,  rate ∈ [rate_low, rate_high] (share of buyers who rate)
  uncertainty  = 90% Poisson interval on the review count  ×  the rate range
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

Z = 1.645
DEFAULT_SHARE = 0.3


@dataclass(frozen=True)
class RunRate:
    window_start: datetime
    window_end: datetime
    window_days: float
    written_reviews: int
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


@dataclass(frozen=True)
class Bucket:
    start: datetime
    end: datetime
    days: float
    written_reviews: int
    units_low: float
    units_mid: float
    units_high: float
    partial: bool  # shorter than a full bucket (cut by coverage or by "now")


@dataclass(frozen=True)
class ScopeAnalysis:
    scope: str  # "nm" (this colour) or "card" (all colours)
    run_rate: RunRate | None
    series: list[Bucket]
    bucket: str  # "day" | "week"


@dataclass(frozen=True)
class ProductAnalysis:
    now: datetime
    covered_since: datetime | None
    coverage_days: float
    written_share: float
    written_share_assumed: bool
    rate_low: float
    rate_high: float
    rate_source: str
    price_minor: int | None
    nm: ScopeAnalysis
    card: ScopeAnalysis
    warnings: list[str] = field(default_factory=list)


def _units(n_written: float, days: float, share: float, rate_lo: float, rate_hi: float) -> tuple[float, float, float]:
    if days <= 0:
        return 0.0, 0.0, 0.0
    lo_n = max(0.0, n_written - Z * math.sqrt(n_written))
    hi_n = n_written + Z * math.sqrt(n_written) + 1.0
    mid = n_written / share / math.sqrt(rate_lo * rate_hi) / days
    return lo_n / share / rate_hi / days, mid, hi_n / share / rate_lo / days


def run_rate(dates: Sequence[datetime], start: datetime, end: datetime, share: float, rate_lo: float,
             rate_hi: float, price_minor: int | None) -> RunRate | None:
    days = (end - start).total_seconds() / 86400
    if days < 0.5:
        return None
    n = sum(1 for d in dates if start <= d <= end)
    lo, mid, hi = _units(n, days, share, rate_lo, rate_hi)

    def rev(u: int) -> int | None:
        return u * price_minor if price_minor else None

    u30 = (math.floor(lo * 30), round(mid * 30), math.ceil(hi * 30))
    return RunRate(
        window_start=start, window_end=end, window_days=round(days, 2), written_reviews=n,
        ratings_per_day=round(n / share / days, 2), units_per_day_low=round(lo, 1), units_per_day_mid=round(mid, 1),
        units_per_day_high=round(hi, 1), units_30d_low=u30[0], units_30d_mid=u30[1], units_30d_high=u30[2],
        revenue_30d_low_minor=rev(u30[0]), revenue_30d_mid_minor=rev(u30[1]), revenue_30d_high_minor=rev(u30[2]),
    )


MSK = timedelta(hours=3)  # WB days are Moscow days


def series(dates: Sequence[datetime], start: datetime, end: datetime, share: float, rate_lo: float, rate_hi: float,
           max_buckets: int = 26) -> tuple[list[Bucket], str]:
    """Estimated buyouts per WHOLE Moscow calendar day (or 7-day block if > 20 days are covered).

    The first day (coverage starts mid-day) and today (not over yet) are left out of the chart, so every bar
    is comparable; they still count in the run-rate."""
    start, end = start.astimezone(UTC), end.astimezone(UTC)
    first = (start + MSK).date()
    if (start + MSK).time() != datetime.min.time():
        first += timedelta(days=1)
    last = (end + MSK).date() - timedelta(days=1)
    span = (last - first).days + 1
    if span <= 0:
        return [], "day"
    step = 1 if span < 21 else 7
    local_days = sorted((d.astimezone(UTC) + MSK).date() for d in dates)
    out: list[Bucket] = []
    b_last = last
    while (b_last - first).days + 1 >= step and len(out) < max_buckets:
        b_first = b_last - timedelta(days=step - 1)
        n = sum(1 for d in local_days if b_first <= d <= b_last)
        lo, mid, hi = _units(n, step, share, rate_lo, rate_hi)
        s_dt = datetime.combine(b_first, datetime.min.time(), UTC) - MSK
        e_dt = datetime.combine(b_last + timedelta(days=1), datetime.min.time(), UTC) - MSK
        out.append(Bucket(start=s_dt, end=e_dt, days=step, written_reviews=n, units_low=round(lo * step, 1),
                          units_mid=round(mid * step, 1), units_high=round(hi * step, 1), partial=False))
        b_last = b_first - timedelta(days=1)
    return list(reversed(out)), "day" if step == 1 else "week"


def analyze(nm_dates: Sequence[datetime], card_dates: Sequence[datetime], covered_since: datetime | None,
            now: datetime, written_share: float | None, rate_lo: float, rate_hi: float, rate_source: str,
            price_minor: int | None, horizon_days: int = 30) -> ProductAnalysis:
    warnings: list[str] = []
    assumed = written_share is None or written_share < 0.01
    share = DEFAULT_SHARE if assumed else float(written_share)  # type: ignore[arg-type]
    if assumed:
        warnings.append("written_share_unknown")
    if price_minor is None:
        warnings.append("no_price")
    if covered_since is None:
        warnings.append("no_review_data")
        empty = ScopeAnalysis("nm", None, [], "day")
        return ProductAnalysis(now, None, 0, share, assumed, rate_lo, rate_hi, rate_source, price_minor, empty,
                               ScopeAnalysis("card", None, [], "day"), warnings)
    window_start = max(covered_since, now - timedelta(days=horizon_days))
    coverage_days = (now - covered_since).total_seconds() / 86400
    if coverage_days < horizon_days:
        warnings.append("short_window")
    series_start = max(covered_since, now - timedelta(days=7 * 26))
    if covered_since.year < 2010 and card_dates:  # whole history covered: start the chart at the first review
        series_start = max(series_start, min(card_dates) - timedelta(days=1))

    def scope(name: str, dates: Sequence[datetime]) -> ScopeAnalysis:
        rr = run_rate(dates, window_start, now, share, rate_lo, rate_hi, price_minor)
        s, b = series(dates, series_start, now, share, rate_lo, rate_hi)
        return ScopeAnalysis(name, rr, s, b)

    return ProductAnalysis(
        now=now, covered_since=covered_since, coverage_days=round(coverage_days, 1), written_share=share,
        written_share_assumed=assumed, rate_low=rate_lo, rate_high=rate_hi, rate_source=rate_source,
        price_minor=price_minor, nm=scope("nm", nm_dates), card=scope("card", card_dates), warnings=warnings,
    )
