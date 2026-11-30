"""Connecting the seller's own WB account, cost prices, and P&L settings."""

from datetime import UTC, date, datetime
from typing import Any

from fastapi import APIRouter, File, HTTPException, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy import delete, select

from app.deps import EnqueueSyncDep, SessionDep, UserDep
from app.models import MARKETPLACE_WB, CostPrice, SellerAccount, User
from app.seller import crypto
from app.seller.service import parse_cost_csv, seller_catalog, upsert_costs

router = APIRouter(prefix="/api/v1/seller", tags=["seller"])

MAX_CSV_BYTES = 2_000_000


class ConnectIn(BaseModel):
    token: str = Field(min_length=20, max_length=4000)


class SellerStatusOut(BaseModel):
    connected: bool
    marketplace: str = MARKETPLACE_WB
    token_hint: str | None = None
    status: str | None = None
    is_demo: bool = False
    last_sync_at: datetime | None = None
    last_error: str | None = None
    datasets: dict[str, Any] = {}


class CostItemIn(BaseModel):
    nm_id: int = Field(gt=0)
    cost_minor: int = Field(ge=0, le=10_000_000_000)
    valid_from: date | None = None


class CostsIn(BaseModel):
    items: list[CostItemIn] = Field(min_length=1, max_length=5000)


class CostRowOut(BaseModel):
    nm_id: int
    vendor_code: str | None
    title: str | None
    cost_minor: int | None
    valid_from: date | None


class CsvImportOut(BaseModel):
    imported: int
    errors: list[dict[str, Any]]


class SettingsIn(BaseModel):
    tax_percent: float = Field(ge=0, le=30)


def get_account(session: SessionDep, user: User) -> SellerAccount | None:
    return session.scalar(select(SellerAccount).where(SellerAccount.user_id == user.id,
                                                      SellerAccount.marketplace == MARKETPLACE_WB))


def _status(acc: SellerAccount | None) -> SellerStatusOut:
    if acc is None:
        return SellerStatusOut(connected=False)
    return SellerStatusOut(connected=True, token_hint=acc.token_hint, status=acc.status, is_demo=acc.is_demo,
                           last_sync_at=acc.last_sync_at, last_error=acc.last_error, datasets=acc.sync_state or {})


@router.get("/status", response_model=SellerStatusOut)
def seller_status(user: UserDep, session: SessionDep) -> SellerStatusOut:
    return _status(get_account(session, user))


@router.post("/wb/connect", response_model=SellerStatusOut, status_code=status.HTTP_202_ACCEPTED)
def connect(body: ConnectIn, user: UserDep, session: SessionDep, enqueue: EnqueueSyncDep) -> SellerStatusOut:
    token = body.token.strip()
    if any(c.isspace() for c in token):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_token_format")
    try:
        enc = crypto.encrypt(token)
    except crypto.SecretsKeyMissing:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "secrets_key_not_configured") from None
    acc = get_account(session, user)
    if acc is None:
        acc = SellerAccount(user_id=user.id, marketplace=MARKETPLACE_WB, token_encrypted=enc,
                            token_hint=crypto.hint(token), status="pending", sync_state={})
        session.add(acc)
    else:  # new token: keep synced data, reset status
        acc.token_encrypted, acc.token_hint, acc.status, acc.last_error = enc, crypto.hint(token), "pending", None
        acc.is_demo = False
    session.commit()
    enqueue(acc.id)
    return _status(acc)


@router.delete("/wb", status_code=status.HTTP_204_NO_CONTENT)
def disconnect(user: UserDep, session: SessionDep) -> None:
    """Deletes the token AND all synced store data."""
    session.execute(delete(SellerAccount).where(SellerAccount.user_id == user.id,
                                                SellerAccount.marketplace == MARKETPLACE_WB))
    session.commit()


@router.post("/sync", response_model=SellerStatusOut, status_code=status.HTTP_202_ACCEPTED)
def sync_now(user: UserDep, session: SessionDep, enqueue: EnqueueSyncDep) -> SellerStatusOut:
    acc = get_account(session, user)
    if acc is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "not_connected")
    if acc.is_demo:
        raise HTTPException(status.HTTP_409_CONFLICT, "demo_account")
    acc.status = "syncing"
    session.commit()
    enqueue(acc.id)
    return _status(acc)


@router.get("/cost-prices", response_model=list[CostRowOut])
def list_costs(user: UserDep, session: SessionDep) -> list[CostRowOut]:
    acc = get_account(session, user)
    catalog = seller_catalog(session, acc.id) if acc else {}
    latest: dict[int, CostPrice] = {}
    for c in session.scalars(select(CostPrice).where(CostPrice.user_id == user.id).order_by(CostPrice.valid_from)):
        latest[c.nm_id] = c
    nms = sorted(set(catalog) | set(latest))
    return [CostRowOut(nm_id=nm, vendor_code=catalog.get(nm, {}).get("vendor_code"),
                       title=catalog.get(nm, {}).get("title"),
                       cost_minor=latest[nm].cost_minor if nm in latest else None,
                       valid_from=latest[nm].valid_from if nm in latest else None) for nm in nms]


@router.put("/cost-prices", response_model=CsvImportOut)
def put_costs(body: CostsIn, user: UserDep, session: SessionDep) -> CsvImportOut:
    today = datetime.now(UTC).date()
    n = upsert_costs(session, user.id, [(i.nm_id, i.cost_minor, i.valid_from or today) for i in body.items])
    return CsvImportOut(imported=n, errors=[])


@router.post("/cost-prices/import", response_model=CsvImportOut)
async def import_costs(user: UserDep, session: SessionDep, file: UploadFile = File(...)) -> CsvImportOut:
    raw = await file.read(MAX_CSV_BYTES + 1)
    if len(raw) > MAX_CSV_BYTES:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "file_too_large")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = raw.decode("cp1251", errors="replace")  # Excel on Windows (Russian locale)
    acc = get_account(session, user)
    catalog = seller_catalog(session, acc.id) if acc else {}
    vendor_to_nm = {str(v["vendor_code"]): nm for nm, v in catalog.items() if v.get("vendor_code")}
    res = parse_cost_csv(text, vendor_to_nm, datetime.now(UTC).date())
    n = upsert_costs(session, user.id, res.rows)
    return CsvImportOut(imported=n, errors=[{"line": ln, "error": e} for ln, e in res.errors[:200]])


@router.put("/settings")
def put_settings(body: SettingsIn, user: UserDep, session: SessionDep) -> dict[str, float]:
    u = session.merge(user)
    u.tax_percent = body.tax_percent
    session.commit()
    return {"tax_percent": u.tax_percent}
