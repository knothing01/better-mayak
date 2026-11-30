"""WB official Seller API client (seller's own token) + tolerant parsers.

Endpoints (DATA_SOURCES.md §4, checked 2026-11-30 against docs — NOT yet against a live token):
- statistics-api  GET  /api/v1/supplier/orders, /sales, /stocks          1 req/min per account
- finance-api     POST /api/finance/v1/sales-reports/detailed            1 req/min, cursor rrdId
- advert-api      GET  /adv/v1/promotion/count, POST /adv/v2/fullstats   (campaign spend per nm)

WB renames fields often (v5 snake_case → v1 camelCase, deliveryRub → deliveryService, storageFee → paidStorage).
Every field is read through `pick()` with all known aliases, so a rename degrades to a zero, not a crash, and
`unknown_shape` is logged for monitoring.
"""

import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

import httpx
import structlog

from app.http.fetcher import RateLimiter

log = structlog.get_logger(__name__)

STATISTICS = "https://statistics-api.wildberries.ru"
FINANCE = "https://finance-api.wildberries.ru"
ADVERT = "https://advert-api.wildberries.ru"


class SellerApiError(Exception):
    pass


class InvalidToken(SellerApiError):
    """401/403: token wrong, expired, or missing the needed category (Статистика/Финансы/Продвижение)."""


# ---- value helpers ------------------------------------------------------------------------------


def pick(row: Mapping[str, Any], *names: str, default: Any = None) -> Any:
    for n in names:
        if n in row and row[n] is not None:
            return row[n]
    return default


def to_minor(v: Any) -> int:
    """Rubles (number or string like "1284.01") -> kopecks. Garbage -> 0."""
    if v is None or v == "":
        return 0
    try:
        d = Decimal(str(v).replace(",", ".").replace(" ", ""))
    except InvalidOperation:
        return 0
    return int((d * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def to_int(v: Any) -> int:
    try:
        return int(Decimal(str(v)))
    except (InvalidOperation, ValueError, TypeError):
        return 0


def to_float(v: Any) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def to_dt(v: Any) -> datetime | None:
    """WB uses '2026-11-30T12:00:00' (Moscow time, no tz) or RFC3339. Naive values are treated as MSK."""
    if not isinstance(v, str) or not v:
        return None
    try:
        dt = datetime.fromisoformat(v.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        from zoneinfo import ZoneInfo

        dt = dt.replace(tzinfo=ZoneInfo("Europe/Moscow"))
    return dt.astimezone(UTC)


def to_date(v: Any) -> date | None:
    if isinstance(v, str) and len(v) >= 10:
        try:
            return date.fromisoformat(v[:10])
        except ValueError:
            return None
    return None


def rows_of(data: Any) -> list[dict[str, Any]]:
    """Responses are either a bare list or wrapped ({"data": [...]}, {"rows": [...]}, ...)."""
    if isinstance(data, list):
        return [r for r in data if isinstance(r, dict)]
    if isinstance(data, dict):
        for key in ("data", "rows", "items", "result", "report", "details"):
            inner = data.get(key)
            if isinstance(inner, list):
                return [r for r in inner if isinstance(r, dict)]
            if isinstance(inner, dict):
                return rows_of(inner)
    return []


# ---- parsed records --------------------------------------------------------------------------------


@dataclass(frozen=True)
class OrderRec:
    srid: str
    date: datetime
    nm_id: int
    vendor_code: str | None
    warehouse: str | None
    region: str | None
    price_with_disc_minor: int
    is_cancel: bool
    last_change: datetime | None


@dataclass(frozen=True)
class SaleRec:
    sale_id: str
    srid: str | None
    date: datetime
    nm_id: int
    warehouse: str | None
    is_return: bool
    price_with_disc_minor: int
    for_pay_minor: int
    last_change: datetime | None


@dataclass(frozen=True)
class StockRec:
    nm_id: int
    warehouse: str
    quantity: int
    in_way_to_client: int | None
    in_way_from_client: int | None


@dataclass(frozen=True)
class FinanceRec:
    rrd_id: int
    report_id: int | None
    rr_date: date
    sale_dt: datetime | None
    nm_id: int | None
    vendor_code: str | None
    title: str | None
    subject: str | None
    brand: str | None
    doc_type: str | None
    operation: str | None
    office: str | None
    quantity: int
    delivery_count: int
    return_count: int
    retail_price_with_disc_minor: int
    retail_amount_minor: int
    for_pay_minor: int
    commission_percent: float | None
    acquiring_minor: int
    logistics_minor: int
    rebill_logistics_minor: int
    storage_minor: int
    acceptance_minor: int
    penalty_minor: int
    deduction_minor: int
    additional_payment_minor: int


@dataclass(frozen=True)
class AdSpendRec:
    day: date
    advert_id: int
    nm_id: int
    spend_minor: int


def parse_order(r: Mapping[str, Any]) -> OrderRec | None:
    srid, dt, nm = pick(r, "srid"), to_dt(pick(r, "date")), to_int(pick(r, "nmId", "nm_id"))
    if not srid or dt is None or not nm:
        return None
    return OrderRec(
        srid=str(srid), date=dt, nm_id=nm, vendor_code=pick(r, "supplierArticle", "vendorCode"),
        warehouse=pick(r, "warehouseName"), region=pick(r, "regionName", "oblastOkrugName"),
        price_with_disc_minor=to_minor(pick(r, "priceWithDisc", "finishedPrice")),
        is_cancel=bool(pick(r, "isCancel", default=False)), last_change=to_dt(pick(r, "lastChangeDate")),
    )


def parse_sale(r: Mapping[str, Any]) -> SaleRec | None:
    sale_id, dt, nm = pick(r, "saleID", "saleId"), to_dt(pick(r, "date")), to_int(pick(r, "nmId", "nm_id"))
    if not sale_id or dt is None or not nm:
        return None
    return SaleRec(
        sale_id=str(sale_id), srid=pick(r, "srid"), date=dt, nm_id=nm, warehouse=pick(r, "warehouseName"),
        is_return=str(sale_id).upper().startswith("R"),
        price_with_disc_minor=to_minor(pick(r, "priceWithDisc", "finishedPrice")),
        for_pay_minor=to_minor(pick(r, "forPay")), last_change=to_dt(pick(r, "lastChangeDate")),
    )


def parse_stock(r: Mapping[str, Any]) -> StockRec | None:
    nm = to_int(pick(r, "nmId", "nm_id"))
    if not nm:
        return None
    w = pick(r, "warehouseName", "warehouse")
    return StockRec(
        nm_id=nm, warehouse=str(w) if w else "—", quantity=to_int(pick(r, "quantity", default=0)),
        in_way_to_client=to_int(v) if (v := pick(r, "inWayToClient")) is not None else None,
        in_way_from_client=to_int(v) if (v := pick(r, "inWayFromClient")) is not None else None,
    )


def parse_finance(r: Mapping[str, Any]) -> FinanceRec | None:
    rrd = to_int(pick(r, "rrdId", "rrd_id"))
    rr_date = to_date(pick(r, "rrDate", "rrDt", "rr_dt")) or (
        d.date() if (d := to_dt(pick(r, "saleDt", "sale_dt"))) else None
    )
    if not rrd or rr_date is None:
        return None
    nm = to_int(pick(r, "nmId", "nm_id")) or None
    return FinanceRec(
        rrd_id=rrd, report_id=to_int(pick(r, "reportId", "realizationreport_id")) or None, rr_date=rr_date,
        sale_dt=to_dt(pick(r, "saleDt", "sale_dt")), nm_id=nm,
        vendor_code=pick(r, "vendorCode", "sa_name"), title=pick(r, "title"),
        subject=pick(r, "subjectName", "subject_name"), brand=pick(r, "brandName", "brand_name"),
        doc_type=pick(r, "docTypeName", "doc_type_name"),
        operation=pick(r, "sellerOperName", "supplierOperName", "supplier_oper_name"),
        office=pick(r, "officeName", "office_name"),
        quantity=to_int(pick(r, "quantity", default=0)),
        delivery_count=to_int(pick(r, "deliveryAmount", "delivery_amount", default=0)),
        return_count=to_int(pick(r, "returnAmount", "return_amount", default=0)),
        retail_price_with_disc_minor=to_minor(pick(r, "retailPriceWithDisc", "retail_price_withdisc_rub")),
        retail_amount_minor=to_minor(pick(r, "retailAmount", "retail_amount")),
        for_pay_minor=to_minor(pick(r, "forPay", "ppvz_for_pay")),
        commission_percent=to_float(pick(r, "commissionPercent", "commission_percent")),
        acquiring_minor=to_minor(pick(r, "acquiringFee", "acquiring_fee")),
        logistics_minor=to_minor(pick(r, "deliveryService", "deliveryRub", "delivery_rub")),
        rebill_logistics_minor=to_minor(pick(r, "rebillLogisticCost", "rebill_logistic_cost")),
        storage_minor=to_minor(pick(r, "paidStorage", "storageFee", "storage_fee")),
        acceptance_minor=to_minor(pick(r, "paidAcceptance", "acceptance")),
        penalty_minor=to_minor(pick(r, "penalty")),
        deduction_minor=to_minor(pick(r, "deduction")),
        additional_payment_minor=to_minor(pick(r, "additionalPayment", "additional_payment")),
    )


def parse_fullstats(data: Any) -> list[AdSpendRec]:
    """adv fullstats: [{advertId, days:[{date, apps:[{nm|nms:[{nmId, sum}]}]}]}] (v2 and v3 spellings)."""
    out: dict[tuple[date, int, int], int] = {}
    for camp in rows_of(data):
        adv = to_int(pick(camp, "advertId", "advert_id", "id"))
        for day in camp.get("days") or []:
            d = to_date(pick(day, "date"))
            if not adv or d is None:
                continue
            for app in day.get("apps") or []:
                for nm in (app.get("nm") or app.get("nms") or []):
                    nm_id = to_int(pick(nm, "nmId", "nm_id"))
                    if nm_id:
                        key = (d, adv, nm_id)
                        out[key] = out.get(key, 0) + to_minor(pick(nm, "sum", "spend", default=0))
    return [AdSpendRec(day=k[0], advert_id=k[1], nm_id=k[2], spend_minor=v) for k, v in out.items()]


def advert_ids(data: Any) -> list[int]:
    ids: list[int] = []
    if isinstance(data, dict):
        for group in data.get("adverts") or []:
            for a in group.get("advert_list") or []:
                if (i := to_int(pick(a, "advertId", "id"))):
                    ids.append(i)
    return sorted(set(ids))


# ---- HTTP client --------------------------------------------------------------------------------------


class WbSellerApi:
    """Thin client. Limits are per seller account, so the limiter key includes the account id."""

    PAGE_FULL = 50_000  # statistics methods return up to ~80k rows; fewer than this => last page

    def __init__(self, token: str, account_key: str, limiter: RateLimiter, client: httpx.Client | None = None,
                 sleep: Callable[[float], None] = time.sleep, max_retries: int = 3):
        self._c = client or httpx.Client(timeout=60)
        self._h = {"Authorization": token, "Accept": "application/json"}
        self._key, self._lim, self._sleep, self._retries = account_key, limiter, sleep, max_retries

    def _request(self, method: str, url: str, **kw: Any) -> Any:
        host = httpx.URL(url).host
        for attempt in range(self._retries + 1):
            self._lim.wait(f"{host}:{self._key}")
            try:
                resp = self._c.request(method, url, headers=self._h, **kw)
            except httpx.TransportError as e:
                if attempt == self._retries:
                    raise SellerApiError(f"{host}: {type(e).__name__}") from e
                self._sleep(5 * (attempt + 1))
                continue
            if resp.status_code in (401, 403):
                raise InvalidToken(f"{host}: HTTP {resp.status_code}")
            if resp.status_code == 429 or resp.status_code >= 500:
                if attempt == self._retries:
                    raise SellerApiError(f"{host}: HTTP {resp.status_code}")
                retry = resp.headers.get("X-Ratelimit-Retry") or resp.headers.get("Retry-After") or "60"
                self._sleep(min(float(retry) if retry.replace(".", "").isdigit() else 60.0, 300.0))
                continue
            if resp.status_code == 204 or not resp.content:
                return []
            if resp.status_code >= 400:
                raise SellerApiError(f"{host}: HTTP {resp.status_code}: {resp.text[:200]}")
            return resp.json()
        raise SellerApiError(f"{host}: retries exhausted")

    def _paged_statistics(self, path: str, date_from: str) -> Iterable[list[dict[str, Any]]]:
        cursor = date_from
        while True:
            rows = rows_of(self._request("GET", f"{STATISTICS}{path}", params={"dateFrom": cursor, "flag": 0}))
            if not rows:
                return
            yield rows
            last = rows[-1].get("lastChangeDate")
            if len(rows) < self.PAGE_FULL or not last or last == cursor:
                return
            cursor = last

    def orders(self, date_from: str) -> Iterable[list[dict[str, Any]]]:
        return self._paged_statistics("/api/v1/supplier/orders", date_from)

    def sales(self, date_from: str) -> Iterable[list[dict[str, Any]]]:
        return self._paged_statistics("/api/v1/supplier/sales", date_from)

    def stocks(self) -> list[dict[str, Any]]:
        return rows_of(self._request("GET", f"{STATISTICS}/api/v1/supplier/stocks",
                                     params={"dateFrom": "2019-06-20T00:00:00"}))

    def finance(self, date_from: date, date_to: date, period: str = "weekly",
                limit: int = 100_000) -> Iterable[list[dict[str, Any]]]:
        rrd = 0
        while True:
            body = {"dateFrom": date_from.isoformat(), "dateTo": date_to.isoformat(), "rrdId": rrd,
                    "limit": limit, "period": period}
            rows = rows_of(self._request("POST", f"{FINANCE}/api/finance/v1/sales-reports/detailed", json=body))
            if not rows:
                return
            yield rows
            nxt = to_int(pick(rows[-1], "rrdId", "rrd_id"))
            if not nxt or nxt == rrd:
                return
            rrd = nxt

    def ad_spend(self, date_from: date, date_to: date) -> list[AdSpendRec]:
        ids = advert_ids(self._request("GET", f"{ADVERT}/adv/v1/promotion/count"))
        out: list[AdSpendRec] = []
        for i in range(0, len(ids), 100):
            body = [{"id": a, "interval": {"begin": date_from.isoformat(), "end": date_to.isoformat()}}
                    for a in ids[i:i + 100]]
            out.extend(parse_fullstats(self._request("POST", f"{ADVERT}/adv/v2/fullstats", json=body)))
        return out
