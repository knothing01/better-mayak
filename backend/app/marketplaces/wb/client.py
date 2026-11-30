"""WB public static-data client. Only files verified as public and unchallenged (DATA_SOURCES.md §2).

It never calls WB's storefront APIs (`/__internal/u-card`, `/__internal/u-search`): those are
anti-bot protected, and live price/search data comes from the browser extension instead.
"""

from collections.abc import Callable, Sequence
from typing import TypeVar

from app.http.fetcher import Blocked, Fetcher, FetchFailed, FetchResult
from app.marketplaces.wb import parsers, urls

T = TypeVar("T")


class WbPublicClient:
    def __init__(self, fetcher: Fetcher, static_hosts: Sequence[str] = urls.DEFAULT_STATIC_HOSTS,
                 feedback_hosts: Sequence[str] = urls.FEEDBACK_HOSTS):
        self._f = fetcher
        self._static = list(static_hosts)
        self._fb = list(feedback_hosts)

    def _get_any(self, hosts: Sequence[str], build: Callable[[str], str], source: str) -> tuple[FetchResult, str]:
        """Try mirrors in order; move on only when a mirror fails or is blocked (not on 404)."""
        errors: list[Exception] = []
        for host in hosts:
            url = build(host)
            try:
                return self._f.get_json(url, source), url
            except (Blocked, FetchFailed) as e:
                errors.append(e)
        blocked = [e for e in errors if isinstance(e, Blocked)]
        if blocked and len(blocked) == len(errors):
            raise blocked[0]
        raise FetchFailed("; ".join(str(e) for e in errors))

    def _parse(self, res: FetchResult, url: str, source: str, parse: Callable[[object], T]) -> T | None:
        if res.status == 404:
            return None
        try:
            return parse(res.data)
        except parsers.ShapeError as e:
            self._f.report_shape_error(source, url, str(e))
            raise FetchFailed(f"{source}: {e}") from e

    def card(self, nm: int) -> parsers.CardMeta | None:
        res, url = self._get_any(self._static, lambda h: urls.card_url(h, nm), "wb.card")
        return self._parse(res, url, "wb.card", parsers.parse_card)

    def seller(self, nm: int) -> parsers.SellerInfo | None:
        res, url = self._get_any(self._static, lambda h: urls.sellers_url(h, nm), "wb.sellers")
        return self._parse(res, url, "wb.sellers", parsers.parse_sellers)

    def price_history(self, nm: int) -> list[parsers.PricePoint]:
        res, url = self._get_any(self._static, lambda h: urls.price_history_url(h, nm), "wb.price_history")
        return self._parse(res, url, "wb.price_history", parsers.parse_price_history) or []

    def reviews(self, imt_id: int, nm: int) -> parsers.ReviewsSummary | None:
        res, url = self._get_any(self._fb, lambda h: urls.feedbacks_url(h, imt_id), "wb.feedbacks")
        return self._parse(res, url, "wb.feedbacks", lambda d: parsers.parse_feedbacks(d, nm))
