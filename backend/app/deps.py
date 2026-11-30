from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.db import get_session
from app.marketplaces.wb.client import WbPublicClient
from app.models import User
from app.security import decode_access_token
from app.wiring import build_wb_client

_bearer = HTTPBearer(auto_error=False)

SessionDep = Annotated[Session, Depends(get_session)]


def current_user(
    session: SessionDep, creds: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]
) -> User:
    uid = decode_access_token(creds.credentials) if creds else None
    user = session.get(User, uid) if uid is not None else None
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "not_authenticated",
                            headers={"WWW-Authenticate": "Bearer"})
    return user


def wb_client() -> WbPublicClient:
    return build_wb_client()


UserDep = Annotated[User, Depends(current_user)]
WbClientDep = Annotated[WbPublicClient, Depends(wb_client)]


def enqueue_seller_sync() -> Callable[[int], None]:
    """Returns a function that schedules a background sync of one seller account."""

    def _send(account_id: int) -> None:
        from app.worker import celery_app

        celery_app.send_task("app.worker.sync_seller", args=[account_id])

    return _send


EnqueueSyncDep = Annotated[Callable[[int], None], Depends(enqueue_seller_sync)]
