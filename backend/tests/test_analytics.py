from datetime import UTC, date, datetime, timedelta

import pytest

from app.analytics.positions import Observation, daily_best_positions, normalize_query
from app.analytics.reviews import daily_counts, merge_coverage, range_stats, velocity_from_counts

T0 = datetime(2026, 11, 1, 12, tzinfo=UTC)


def d(day: int, hour: int = 12) -> datetime:
    return datetime(2026, 11, day, hour, tzinfo=UTC)


def test_daily_counts_zero_filled() -> None:
    out = daily_counts([d(2), d(2, 23), d(4), d(9)], date(2026, 11, 1), date(2026, 11, 4))
    assert out == {date(2026, 11, 1): 0, date(2026, 11, 2): 2, date(2026, 11, 3): 0, date(2026, 11, 4): 1}


def test_range_stats_complete_and_incomplete() -> None:
    created = [d(2), d(3), d(3), d(10)]
    full = range_stats(created, date(2026, 11, 1), date(2026, 11, 10), covered_since=d(1, 0))
    assert (full.reviews, full.days, full.per_day, full.complete) == (4, 10, 0.4, True)
    partial = range_stats(created, date(2026, 11, 1), date(2026, 11, 10), covered_since=d(3, 0))
    assert partial.complete is False and partial.covered_from == date(2026, 11, 3)
    with pytest.raises(ValueError):
        range_stats(created, date(2026, 11, 2), date(2026, 11, 1), None)


def test_velocity_from_counts() -> None:
    pts = [(T0, 100), (T0 + timedelta(days=1), 110), (T0 + timedelta(days=4), 140)]
    assert velocity_from_counts(pts) == 10.0
    assert velocity_from_counts([(T0, 100)]) is None
    assert velocity_from_counts([(T0, 100), (T0 + timedelta(hours=3), 105)]) is None  # span too short
    assert velocity_from_counts([(T0, 100), (T0 + timedelta(days=2), 90)]) == 0  # WB removed reviews


def test_merge_coverage() -> None:
    epoch = datetime(2000, 1, 1, tzinfo=UTC)
    # Full list => covered since the beginning.
    assert merge_coverage(None, None, d(5), False, d(10), epoch) == epoch
    # First truncated fetch => covered since the oldest listed review.
    assert merge_coverage(None, None, d(5), True, d(10), epoch) == d(5)
    # Next day, list overlaps previous fetch => coverage keeps extending back.
    assert merge_coverage(d(5), d(10), d(9), True, d(11), epoch) == d(5)
    # Gap (oldest listed is after previous fetch) => coverage restarts.
    assert merge_coverage(d(5), d(10), d(20), True, d(25), epoch) == d(20)


def test_normalize_query() -> None:
    assert normalize_query("  Футболка   Мужская Чёрная ") == "футболка мужская черная"


def test_daily_best_positions() -> None:
    obs = [
        Observation(d(1, 9), 100, [["111", 5, False], ["222", 40, True]]),
        Observation(d(1, 18), 100, [["111", 3, True], ["222", 41, False]]),
        Observation(d(2, 9), 100, [["222", 7, False]]),
    ]
    p = daily_best_positions(obs, "111")
    assert [(x.date.day, x.position, x.depth, x.is_ad) for x in p] == [(1, 3, 100, True), (2, None, 100, None)]
