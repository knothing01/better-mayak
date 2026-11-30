"""WB identifiers and public static-file URLs. All URL/host knowledge lives here (survives WB changes).

Verified 2026-11-30 (DATA_SOURCES.md §2): `mow-basket-cdn-NN.geobasket.ru` serves any `vol` from any
NN (it is a geo CDN in front of the per-vol baskets), so we do not need WB's vol→basket table.
"""

import re

# Static CDN hosts, tried in order. Override with WB_STATIC_HOSTS (comma-separated) if WB changes this.
DEFAULT_STATIC_HOSTS: tuple[str, ...] = (
    "mow-basket-cdn-01.geobasket.ru",
    "mow-basket-cdn-02.geobasket.ru",
    "mow-basket-cdn-03.geobasket.ru",
)
FEEDBACK_HOSTS: tuple[str, ...] = ("feedbacks1.wb.ru", "feedbacks2.wb.ru")

_NM_PATTERNS = (
    re.compile(r"wildberries\.[a-z]+/catalog/(\d{4,12})"),
    re.compile(r"wb\.ru/catalog/(\d{4,12})"),
    re.compile(r"[?&]nm=(\d{4,12})"),
)
_BARE_NM = re.compile(r"^\s*(\d{4,12})\s*$")


class InvalidProductRef(ValueError):
    pass


def parse_nm(ref: str) -> int:
    """Accepts an nmId ('16001948') or a product link ('https://www.wildberries.ru/catalog/16001948/detail.aspx')."""
    m = _BARE_NM.match(ref)
    if m:
        return int(m.group(1))
    for pat in _NM_PATTERNS:
        m = pat.search(ref)
        if m:
            return int(m.group(1))
    raise InvalidProductRef(ref)


def vol(nm: int) -> int:
    return nm // 100_000


def part(nm: int) -> int:
    return nm // 1_000


def info_path(nm: int) -> str:
    return f"/vol{vol(nm)}/part{part(nm)}/{nm}/info"


def card_url(host: str, nm: int) -> str:
    return f"https://{host}{info_path(nm)}/ru/card.json"


def sellers_url(host: str, nm: int) -> str:
    return f"https://{host}{info_path(nm)}/sellers.json"


def price_history_url(host: str, nm: int) -> str:
    return f"https://{host}{info_path(nm)}/price-history.json"


def feedbacks_url(host: str, imt_id: int) -> str:
    return f"https://{host}/feedbacks/v1/{imt_id}"


def product_page_url(nm: int) -> str:
    return f"https://www.wildberries.ru/catalog/{nm}/detail.aspx"
