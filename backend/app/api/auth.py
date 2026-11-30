from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import func, select

from app.deps import SessionDep, UserDep
from app.models import User
from app.schemas import ConsentIn, Credentials, TokenOut, UserOut
from app.security import create_access_token, hash_password, verify_password

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


@router.post("/register", response_model=TokenOut, status_code=status.HTTP_201_CREATED)
def register(body: Credentials, session: SessionDep) -> TokenOut:
    email = body.email.lower()
    if session.scalar(select(User.id).where(func.lower(User.email) == email)):
        raise HTTPException(status.HTTP_409_CONFLICT, "email_taken")
    user = User(email=email, password_hash=hash_password(body.password))
    session.add(user)
    session.commit()
    return TokenOut(access_token=create_access_token(user.id))


@router.post("/login", response_model=TokenOut)
def login(body: Credentials, session: SessionDep) -> TokenOut:
    user = session.scalar(select(User).where(func.lower(User.email) == body.email.lower()))
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid_credentials")
    return TokenOut(access_token=create_access_token(user.id))


@router.get("/me", response_model=UserOut)
def me(user: UserDep) -> User:
    return user


@router.put("/me/consent", response_model=UserOut)
def set_consent(body: ConsentIn, user: UserDep, session: SessionDep) -> User:
    user = session.merge(user)
    user.data_sharing_consent = body.data_sharing
    user.data_sharing_consent_at = datetime.now(UTC) if body.data_sharing else None
    session.commit()
    return user
