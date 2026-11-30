"""Pluggable sales-estimator interface. v0 = review heuristic; a model trained on consenting sellers' data can
replace it by registering under another name and setting ESTIMATOR=<name>. Output is ALWAYS a range."""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Protocol


@dataclass(frozen=True)
class EstimateInput:
    start: date
    end: date
    subject_root: str | None
    written_reviews: int  # written reviews created in [start, end]
    reviews_complete: bool  # our review timeline covers the whole period
    written_share: float | None  # written reviews / all ratings (imt-level, from WB)
    rating_delta: int | None  # growth of the public rating count over the period, if snapshots cover it
    price_minor: int | None  # price to convert units into revenue (latest known or user-entered)
    price_source: str | None


@dataclass(frozen=True)
class Estimate:
    units_low: int
    units_mid: int
    units_high: int
    revenue_low_minor: int | None
    revenue_mid_minor: int | None
    revenue_high_minor: int | None
    confidence: str  # "low" | "medium"  (v0 never claims "high")
    is_lower_bound: bool  # data does not cover the whole period => true sales are likely higher
    method: str
    estimator: str
    basis: dict[str, float | int | str | None] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)


class SalesEstimator(Protocol):
    name: str

    def estimate(self, inp: EstimateInput) -> Estimate: ...


_REGISTRY: dict[str, Callable[[], SalesEstimator]] = {}


def register(name: str, factory: Callable[[], SalesEstimator]) -> None:
    _REGISTRY[name] = factory


def get_estimator(name: str) -> SalesEstimator:
    if name not in _REGISTRY:
        raise KeyError(f"unknown estimator {name!r}; registered: {sorted(_REGISTRY)}")
    return _REGISTRY[name]()
