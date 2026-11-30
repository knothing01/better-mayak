from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.security import MAX_PASSWORD_BYTES

Marketplace = Literal["wb"]


class Credentials(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8)

    @field_validator("password")
    @classmethod
    def _bcrypt_limit(cls, v: str) -> str:
        if len(v.encode()) > MAX_PASSWORD_BYTES:
            raise ValueError(f"password longer than {MAX_PASSWORD_BYTES} bytes")
        return v


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    email: str
    data_sharing_consent: bool
    data_sharing_consent_at: datetime | None
    tax_percent: float = 0
    is_demo: bool = False


class ConsentIn(BaseModel):
    data_sharing: bool


class ProductRef(BaseModel):
    """nmId or WB product link."""

    ref: str = Field(min_length=1, max_length=2000)
    marketplace: Marketplace = "wb"


class LatestValues(BaseModel):
    price_minor: int | None = None
    wallet_price_minor: int | None = None
    old_price_minor: int | None = None
    currency: str | None = None
    price_observed_at: datetime | None = None
    price_source: str | None = None
    rating: float | None = None
    review_count: int | None = None
    rating_observed_at: datetime | None = None
    stock_visible: int | None = None
    stock_capped: bool | None = None


class ReviewStatsOut(BaseModel):
    start: date
    end: date
    days: int
    reviews: int
    per_day: float
    complete: bool
    covered_from: date | None


class ProductOut(BaseModel):
    id: int
    marketplace: str
    external_id: str
    url: str
    name: str | None
    brand: str | None
    subject: str | None
    subject_root: str | None
    vendor_code: str | None
    seller_id: str | None
    seller_name: str | None
    seller_inn: str | None
    tracked: bool
    latest: LatestValues
    reviews_last_30d: ReviewStatsOut | None
    review_velocity_per_day: float | None  # from daily review-count snapshots


class PricePointOut(BaseModel):
    ts: datetime
    source: str
    price_minor: int | None
    wallet_price_minor: int | None
    old_price_minor: int | None
    currency: str | None


class RatingPointOut(BaseModel):
    ts: datetime
    source: str
    rating: float | None
    review_count: int | None


class DailyCountOut(BaseModel):
    date: date
    count: int


class HistoryOut(BaseModel):
    product_id: int
    prices: list[PricePointOut]
    ratings: list[RatingPointOut]
    reviews_daily: list[DailyCountOut]
    reviews_covered_from: date | None


class KeywordIn(BaseModel):
    query: str = Field(min_length=1, max_length=200)
    marketplace: Marketplace = "wb"


class KeywordOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    marketplace: str
    query: str
    created_at: datetime


class PositionPointOut(BaseModel):
    date: date
    position: int | None  # None => not found within `depth`
    depth: int
    is_ad: bool | None


class ProductPositionsOut(BaseModel):
    product_id: int
    external_id: str
    points: list[PositionPointOut]


class KeywordPositionsOut(BaseModel):
    keyword_id: int
    query: str
    products: list[ProductPositionsOut]


# ---- extension observations -------------------------------------------------------------------------

MAX_MONEY_MINOR = 10**11  # 1 billion rubles in kopecks; anything above is garbage


class ProductObservationIn(BaseModel):
    marketplace: Marketplace = "wb"
    source: Literal["extension", "manual"] = "extension"
    external_id: str = Field(pattern=r"^\d{4,12}$")
    observed_at: datetime
    price_minor: int | None = Field(default=None, ge=0, le=MAX_MONEY_MINOR)
    wallet_price_minor: int | None = Field(default=None, ge=0, le=MAX_MONEY_MINOR)
    old_price_minor: int | None = Field(default=None, ge=0, le=MAX_MONEY_MINOR)
    currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    rating: float | None = Field(default=None, ge=0, le=5)
    review_count: int | None = Field(default=None, ge=0, le=100_000_000)
    stock_visible: int | None = Field(default=None, ge=0, le=10_000_000)
    dest: int | None = None
    name: str | None = Field(default=None, max_length=500)
    brand: str | None = Field(default=None, max_length=200)
    seller_name: str | None = Field(default=None, max_length=300)


class ProductObservationsIn(BaseModel):
    items: list[ProductObservationIn] = Field(min_length=1, max_length=50)


class SearchItemIn(BaseModel):
    external_id: str = Field(pattern=r"^\d{4,12}$")
    position: int = Field(ge=1, le=10_000)
    is_ad: bool = False


class SearchObservationIn(BaseModel):
    marketplace: Marketplace = "wb"
    query: str = Field(min_length=1, max_length=200)
    observed_at: datetime
    dest: int | None = None
    items: list[SearchItemIn] = Field(min_length=1, max_length=500)


class ObservationResult(BaseModel):
    accepted: int
    ignored: int
