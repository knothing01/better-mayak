"""Search positions from browser-observed result lists (pure functions)."""

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime

_WS = re.compile(r"\s+")


def normalize_query(q: str) -> str:
    return _WS.sub(" ", q.strip().lower().replace("ё", "е"))


@dataclass(frozen=True)
class Observation:
    ts: datetime
    max_position: int
    items: Sequence[Sequence[object]]  # [[external_id, position, is_ad], ...]


@dataclass(frozen=True)
class DailyPosition:
    date: date
    position: int | None  # best (lowest) position seen that day; None => not found within depth
    depth: int  # deepest position any observation of that day covered
    is_ad: bool | None


def daily_best_positions(observations: Iterable[Observation], external_id: str) -> list[DailyPosition]:
    by_day: dict[date, tuple[int | None, int, bool | None]] = {}
    for obs in observations:
        day = obs.ts.date()
        best, depth, ad = by_day.get(day, (None, 0, None))
        depth = max(depth, obs.max_position)
        for item in obs.items:
            ext, pos, is_ad = str(item[0]), int(item[1]), bool(item[2])  # type: ignore[call-overload]
            if ext == external_id and (best is None or pos < best):
                best, ad = pos, is_ad
        by_day[day] = (best, depth, ad)
    return [DailyPosition(d, b, dep, ad) for d, (b, dep, ad) in sorted(by_day.items())]
