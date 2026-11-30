from datetime import UTC, datetime

import pytest

from app.marketplaces.wb import parsers, urls
from tests.conftest import load_fixture


@pytest.mark.parametrize(
    ("ref", "nm"),
    [
        ("16001948", 16001948),
        ("  1845488855 ", 1845488855),
        ("https://www.wildberries.ru/catalog/1845488855/detail.aspx", 1845488855),
        ("https://www.wildberries.ru/catalog/16001948/detail.aspx?size=123&targetUrl=GP", 16001948),
        ("wildberries.ru/catalog/16001948/feedbacks", 16001948),
        ("https://wb.ru/catalog/16001948/detail.aspx", 16001948),
        ("https://www.wildberries.by/catalog/16001948/detail.aspx", 16001948),
    ],
)
def test_parse_nm(ref: str, nm: int) -> None:
    assert urls.parse_nm(ref) == nm


@pytest.mark.parametrize("ref", ["", "abc", "https://www.ozon.ru/product/x-123/", "12"])
def test_parse_nm_invalid(ref: str) -> None:
    with pytest.raises(urls.InvalidProductRef):
        urls.parse_nm(ref)


def test_static_paths_match_observed_urls() -> None:
    # URLs observed in the browser on 2026-11-30.
    assert urls.card_url("mow-basket-cdn-37.geobasket.ru", 1845488855) == (
        "https://mow-basket-cdn-37.geobasket.ru/vol18454/part1845488/1845488855/info/ru/card.json"
    )
    assert urls.price_history_url("h", 16001948) == "https://h/vol160/part16001/16001948/info/price-history.json"


def test_parse_card_real_fixture() -> None:
    c = parsers.parse_card(load_fixture("wb/card_1845488855.json"))
    assert (c.nm_id, c.imt_id) == (1845488855, 4238618362)
    assert c.name == "Футболка из вафельного полотна"
    assert c.subject == "Футболки" and c.subject_root == "Одежда"
    assert c.brand == "ТВОЕ" and c.vendor_code == "107479/FMGR"


def test_parse_card_shape_error() -> None:
    with pytest.raises(parsers.ShapeError):
        parsers.parse_card({"products": []})


def test_parse_sellers_real_fixture() -> None:
    s = parsers.parse_sellers(load_fixture("wb/sellers_1845488855.json"))
    assert s.seller_id == "5359" and s.inn == "7706741162" and s.name == 'ООО "ТВОЕ"'


def test_parse_feedbacks_nm_scope_and_completeness() -> None:
    r = parsers.parse_feedbacks(load_fixture("wb/feedbacks_4238618362.json"), 1845488855)
    assert r.rating_scope == "nm"
    assert r.rating == 5.0 and r.review_count == 10  # matches "10 оценок" on the product page
    assert [x.review_id for x in r.reviews] == ["KB7tWwsZTCkkyIwFtVAo", "Hki60YkRh7TwnF2MHxK8"]
    assert r.reviews[0].created_at == datetime(2026, 11, 25, 10, 23, 42, 433000, tzinfo=UTC)
    assert r.list_complete is True  # 2 listed == feedbackCountWithText


def test_parse_feedbacks_other_nm_falls_back_to_imt_and_filters_reviews() -> None:
    data = load_fixture("wb/feedbacks_4238618362.json")
    r = parsers.parse_feedbacks(data, 1945967959)  # sibling colour, absent from nm distribution
    assert r.rating_scope == "imt" and r.review_count == 10 and r.rating == 5.0
    assert r.reviews == []


def test_parse_feedbacks_weighted_rating_and_truncated_list() -> None:
    data = {
        "feedbackCount": 5000,
        "feedbackCountWithText": 3000,
        "nmValuationDistribution": [{"nm": 1, "valuationDistribution": {"1": 1, "5": 3}}],
        "feedbacks": [{"id": "a", "nmId": 1, "productValuation": 5, "createdDate": "2026-11-01T00:00:00Z"}],
    }
    r = parsers.parse_feedbacks(data, 1)
    assert r.rating == 4.0 and r.review_count == 4
    assert r.list_complete is False


def test_parse_price_history_real_fixture() -> None:
    pts = parsers.parse_price_history(load_fixture("wb/price_history_16001948.json"))
    assert len(pts) == 12
    assert pts[0].price_minor == 30482 and pts[0].currency == "RUB"
    assert pts[-1].ts == datetime(2026, 9, 20, tzinfo=UTC)  # the file is frozen since this week


def test_parse_price_history_skips_garbage() -> None:
    pts = parsers.parse_price_history([{"dt": "x"}, {"dt": 1, "price": {"RUB": -5}}, {"dt": 1, "price": {"RUB": 100}}])
    assert len(pts) == 1
