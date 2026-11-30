"""Demand forecast v1: level (recent mean) × day-of-week seasonality, with honest backtest metrics.

Simple and robust on short, noisy, intermittent marketplace series (WB keeps only 90 days of orders).
Backtest: hold out the last `holdout` days, fit on the rest, compare to a naive baseline (mean of the last
7 days). WAPE = Σ|actual − forecast| / Σ actual.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta


@dataclass(frozen=True)
class Forecast:
    daily: list[tuple[date, float]]
    level: float  # mean units/day the forecast is based on
    weekday_factors: list[float]  # Monday..Sunday


@dataclass(frozen=True)
class Backtest:
    holdout_days: int
    wape: float | None
    mae: float
    bias: float  # mean(forecast - actual); >0 = over-forecasting
    naive_wape: float | None
    actual_total: float
    forecast_total: float


def zero_filled(counts: Mapping[date, float], start: date, end: date) -> list[tuple[date, float]]:
    out: list[tuple[date, float]] = []
    d = start
    while d <= end:
        out.append((d, float(counts.get(d, 0))))
        d += timedelta(days=1)
    return out


def fit(series: Sequence[tuple[date, float]], level_window: int = 28, season_window: int = 56,
        shrink: float = 4.0) -> tuple[float, list[float]]:
    if not series:
        return 0.0, [1.0] * 7
    recent = [v for _, v in series[-level_window:]]
    level = sum(recent) / len(recent)
    season = series[-season_window:]
    overall = sum(v for _, v in season) / len(season)
    factors = []
    for wd in range(7):
        vals = [v for d, v in season if d.weekday() == wd]
        if not vals or overall == 0:
            factors.append(1.0)
            continue
        raw = (sum(vals) / len(vals)) / overall
        w = len(vals) / (len(vals) + shrink)  # few weeks of data => factor shrinks toward 1
        factors.append(w * raw + (1 - w))
    norm = sum(factors) / 7
    return level, [f / norm for f in factors]


def forecast(series: Sequence[tuple[date, float]], horizon: int) -> Forecast:
    level, factors = fit(series)
    last = series[-1][0] if series else date.today()
    daily = [(last + timedelta(days=i), round(level * factors[(last + timedelta(days=i)).weekday()], 3))
             for i in range(1, horizon + 1)]
    return Forecast(daily=daily, level=round(level, 3), weekday_factors=[round(f, 3) for f in factors])


def backtest(series: Sequence[tuple[date, float]], holdout: int = 14) -> Backtest | None:
    if len(series) < holdout + 14:
        return None
    train, test = series[:-holdout], series[-holdout:]
    fc = forecast(train, holdout).daily
    actual = [v for _, v in test]
    pred = [v for _, v in fc]
    naive_level = sum(v for _, v in train[-7:]) / 7
    total = sum(actual)
    abs_err = sum(abs(a - p) for a, p in zip(actual, pred, strict=True))
    naive_err = sum(abs(a - naive_level) for a in actual)
    return Backtest(
        holdout_days=holdout,
        wape=round(abs_err / total, 4) if total else None,
        mae=round(abs_err / holdout, 3),
        bias=round(sum(p - a for a, p in zip(actual, pred, strict=True)) / holdout, 3),
        naive_wape=round(naive_err / total, 4) if total else None,
        actual_total=total,
        forecast_total=round(sum(pred), 2),
    )
