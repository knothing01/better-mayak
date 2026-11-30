"""Estimator v0: buyouts ≈ ratings in the period ÷ share of buyers who rate.

ratings in period: rating-count growth from our daily snapshots when they span the period (best), otherwise
written reviews ÷ written_share (WB lists only written reviews). Uncertainty combines a Poisson interval on the
rating count with the category's rating-rate range. The result counts buyouts (выкупы), not orders.
"""

import json
import math
from functools import lru_cache
from pathlib import Path

from app.estimator.base import Estimate, EstimateInput, register

RATES_FILE = Path(__file__).with_name("category_rates.json")
Z = 1.645  # 90% two-sided


@lru_cache
def _file_rates() -> dict[str, dict[str, float]]:
    data = json.loads(RATES_FILE.read_text(encoding="utf-8"))
    return {k: v for k, v in data.items() if not k.startswith("_")}


class HeuristicV0:
    name = "heuristic_v0"

    def __init__(self, calibrated: dict[str, tuple[float, float, int]] | None = None):
        # subject_root -> (rate_low, rate_high, n_skus) from consenting sellers' data
        self._cal = calibrated or {}

    def rates(self, subject_root: str | None) -> tuple[float, float, str]:
        if subject_root and subject_root in self._cal:
            lo, hi, n = self._cal[subject_root]
            return lo, hi, f"calibrated:{n}"
        fr = _file_rates()
        r = fr.get(subject_root or "", fr["default"])
        return r["low"], r["high"], "category" if subject_root in fr else "default"

    def estimate(self, inp: EstimateInput) -> Estimate:
        warnings: list[str] = []
        if inp.rating_delta is not None and inp.rating_delta >= 0:
            ratings, method, complete = float(inp.rating_delta), "rating_count_growth", True
        else:
            share = inp.written_share
            if share is None or share < 0.01:
                share = 0.3
                warnings.append("written_share_unknown")
            ratings, method, complete = inp.written_reviews / share, "written_reviews", inp.reviews_complete
        if not complete:
            warnings.append("period_not_fully_covered")

        rate_lo, rate_hi, rate_src = self.rates(inp.subject_root)
        r_lo = max(0.0, ratings - Z * math.sqrt(ratings))
        r_hi = ratings + Z * math.sqrt(ratings) + 1.0
        units_low = math.floor(r_lo / rate_hi)
        units_high = math.ceil(r_hi / rate_lo)
        units_mid = round(ratings / math.sqrt(rate_lo * rate_hi))

        def rev(u: int) -> int | None:
            return u * inp.price_minor if inp.price_minor else None

        if inp.price_minor is None:
            warnings.append("no_price")
        confident = complete and ratings >= 10 and "written_share_unknown" not in warnings \
            and rate_src.startswith("calibrated")
        return Estimate(
            units_low=units_low, units_mid=units_mid, units_high=units_high,
            revenue_low_minor=rev(units_low), revenue_mid_minor=rev(units_mid), revenue_high_minor=rev(units_high),
            confidence="medium" if confident else "low", is_lower_bound=not complete, method=method,
            estimator=self.name,
            basis={"ratings_in_period": round(ratings, 1), "written_reviews": inp.written_reviews,
                   "written_share": inp.written_share, "rate_low": rate_lo, "rate_high": rate_hi,
                   "rate_source": rate_src, "price_minor": inp.price_minor, "price_source": inp.price_source,
                   "days": (inp.end - inp.start).days + 1},
            warnings=warnings,
        )


register("heuristic_v0", HeuristicV0)
