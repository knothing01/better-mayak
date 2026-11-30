from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings


class Base(DeclarativeBase):
    pass


@lru_cache
def get_engine() -> Engine:
    # Sessions in UTC: timestamps come back as UTC whatever the server's timezone is.
    return create_engine(get_settings().database_url, pool_pre_ping=True, future=True,
                         connect_args={"options": "-c timezone=UTC"})


@lru_cache
def get_sessionmaker() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), expire_on_commit=False)


def get_session() -> Iterator[Session]:
    """FastAPI dependency: one session per request, committed by the handler."""
    session = get_sessionmaker()()
    try:
        yield session
    finally:
        session.close()
