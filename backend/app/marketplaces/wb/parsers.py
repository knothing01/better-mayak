"""Pure parsers for WB public JSON. Defensive: WB changes shapes without notice."""

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any


class ShapeError(ValueError):
    """The response is JSON but not the shape we expect (WB changed something)."""


@dataclass(frozen=True)
class CardMeta:
    nm_id: int
    imt_id: int
    name: str | None
    subject: str | None
    subject_root: str | None
    vendor_code: str | None
    brand: str | None
    colors: int | None = None  # number of colours (nmIds) in the card


@dataclass(frozen=True)
class SellerInfo:
    seller_id: str | None
    name: str | None
    inn: str | None
    trademark: str | None


@dataclass(frozen=True)
class Review:
    review_id: str
    nm_id: int | None
    created_at: datetime
    stars: int | None


@dataclass(frozen=True)
class ReviewsSummary:
    rating: float | None  # mean stars for this nm (or the whole imt group if nm split is missing)
    review_count: int | None  # number of ratings ("оценки") for this nm
    rating_scope: str  # "nm" or "imt"
    # Most recent *written* reviews of this nm. WB lists only reviews with text (verified 2026-11-30:
    # 10 ratings, 2 listed = feedbackCountWithText), capped at ~1000 for the whole imt group.
    reviews: list[Review] = field(default_factory=list)
    list_complete: bool = False  # True => the list holds every written review of the imt group
    written_share: float | None = None  # feedbackCountWithText / feedbackCount (imt-level)
    group_reviews: list[Review] = field(default_factory=list)  # written reviews of ALL colours of the card
    group_count: int | None = None  # ratings of the whole card (feedbackCount)
    distribution: dict[str, int] | None = None  # this nm's star distribution {"1": n, ..., "5": n}
    # Rating count + mean of EVERY colour of the card, from nmValuationDistribution: {nm: (count, mean)}.
    # Snapshotted over time, the growth of these counts is the per-colour daily sales signal.
    colors: dict[int, tuple[int, float | None]] = field(default_factory=dict)


@dataclass(frozen=True)
class PricePoint:
    ts: datetime
    price_minor: int
    currency: str


def _opt_str(v: Any) -> str | None:
    if v is None:
        return None
    s = str(v).strip()
    return s or None


def parse_card(data: Any) -> CardMeta:
    if not isinstance(data, dict) or "nm_id" not in data or "imt_id" not in data:
        raise ShapeError("card.json: missing nm_id/imt_id")
    raw_selling = data.get("selling")
    selling: dict[str, Any] = raw_selling if isinstance(raw_selling, dict) else {}
    return CardMeta(
        nm_id=int(data["nm_id"]),
        imt_id=int(data["imt_id"]),
        name=_opt_str(data.get("imt_name")),
        subject=_opt_str(data.get("subj_name")),
        subject_root=_opt_str(data.get("subj_root_name")),
        vendor_code=_opt_str(data.get("vendor_code")),
        brand=_opt_str(selling.get("brand_name")),
        colors=len(data["colors"]) if isinstance(data.get("colors"), list) and data["colors"] else None,
    )


def parse_sellers(data: Any) -> SellerInfo:
    if not isinstance(data, dict) or "supplierId" not in data:
        raise ShapeError("sellers.json: missing supplierId")
    return SellerInfo(
        seller_id=_opt_str(data.get("supplierId")),
        name=_opt_str(data.get("supplierName")) or _opt_str(data.get("trademark")),
        inn=_opt_str(data.get("inn")),
        trademark=_opt_str(data.get("trademark")),
    )


def _parse_dt(v: Any) -> datetime | None:
    if not isinstance(v, str):
        return None
    try:
        dt = datetime.fromisoformat(v.replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def _dist_stats(dist: Any) -> tuple[float | None, int | None]:
    """{"1": n1, ..., "5": n5} -> (mean, total)."""
    if not isinstance(dist, dict):
        return None, None
    total = 0
    weighted = 0
    for k, v in dist.items():
        try:
            stars, n = int(k), int(v)
        except (TypeError, ValueError):
            continue
        if 1 <= stars <= 5 and n >= 0:
            total += n
            weighted += stars * n
    if total == 0:
        return None, 0
    return round(weighted / total, 2), total


def parse_feedbacks(data: Any, nm_id: int) -> ReviewsSummary:
    """feedbacks1.wb.ru/feedbacks/v1/{imtId}: reviews are shared by all colours (nm) of one imt group.

    Per-nm counts come from `nmValuationDistribution`; we fall back to imt-level numbers if absent.
    """
    if not isinstance(data, dict) or "feedbackCount" not in data:
        raise ShapeError("feedbacks: missing feedbackCount")

    rating: float | None = None
    count: int | None = None
    scope = "imt"
    dist_raw: Any = None
    colors: dict[int, tuple[int, float | None]] = {}
    for entry in data.get("nmValuationDistribution") or []:
        if not isinstance(entry, dict):
            continue
        try:
            c_nm = int(entry.get("nm"))  # type: ignore[arg-type]
        except (TypeError, ValueError):
            continue
        c_mean, c_count = _dist_stats(entry.get("valuationDistribution"))
        if c_count is not None:
            colors[c_nm] = (c_count, round(c_mean, 3) if c_mean is not None else None)
    for entry in data.get("nmValuationDistribution") or []:
        if isinstance(entry, dict) and str(entry.get("nm")) == str(nm_id):
            rating, count = _dist_stats(entry.get("valuationDistribution"))
            dist_raw = entry.get("valuationDistribution")
            scope = "nm"
            break
    if scope == "imt":
        dist_raw = data.get("valuationDistribution")
        rating, count = _dist_stats(data.get("valuationDistribution"))
        if count is None:
            count = int(data.get("feedbackCount") or 0)
        if rating is None and data.get("valuation") not in (None, ""):
            try:
                rating = float(data["valuation"])
            except (TypeError, ValueError):
                rating = None

    group: list[Review] = []
    for fb in data.get("feedbacks") or []:
        if not isinstance(fb, dict):
            continue
        fb_nm = fb.get("nmId")
        created = _parse_dt(fb.get("createdDate"))
        rid = _opt_str(fb.get("id"))
        if created is None or rid is None:
            continue
        stars = fb.get("productValuation")
        group.append(
            Review(
                review_id=rid,
                nm_id=int(fb_nm) if fb_nm is not None else None,
                created_at=created,
                stars=int(stars) if isinstance(stars, int) else None,
            )
        )
    reviews = [r for r in group if r.nm_id is None or r.nm_id == nm_id]
    distribution: dict[str, int] | None = None
    if isinstance(dist_raw, dict):
        distribution = {}
        for k, v in dist_raw.items():
            try:
                distribution[str(int(k))] = int(v)
            except (TypeError, ValueError):
                continue
    listed = len([f for f in (data.get("feedbacks") or []) if isinstance(f, dict)])
    try:
        with_text = int(data.get("feedbackCountWithText"))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        with_text = None
    list_complete = with_text is not None and listed >= with_text
    try:
        total = int(data.get("feedbackCount") or 0)
    except (TypeError, ValueError):
        total = 0
    written_share = round(with_text / total, 4) if with_text is not None and total > 0 else None
    return ReviewsSummary(rating=rating, review_count=count, rating_scope=scope, reviews=reviews,
                          list_complete=list_complete, written_share=written_share, group_reviews=group,
                          group_count=total or None, distribution=distribution, colors=colors)


def parse_price_history(data: Any) -> list[PricePoint]:
    """[{"dt": unix, "price": {"RUB": kopecks}}, ...]. Weekly; frozen since 2026-09-20 (DATA_SOURCES.md)."""
    if not isinstance(data, list):
        raise ShapeError("price-history: not a list")
    out: list[PricePoint] = []
    for row in data:
        if not isinstance(row, dict) or not isinstance(row.get("price"), dict):
            continue
        try:
            ts = datetime.fromtimestamp(int(row["dt"]), tz=UTC)
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        for cur, val in row["price"].items():
            if isinstance(val, int) and val > 0 and isinstance(cur, str) and len(cur) == 3:
                out.append(PricePoint(ts=ts, price_minor=val, currency=cur.upper()))
                break
    return out
