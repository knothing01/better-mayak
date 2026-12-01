from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api import auth, keywords, observations, products, seller, store
from app.config import get_settings
from app.db import get_sessionmaker
from app.logging_setup import setup_logging
from app.wiring import get_redis, redis_enabled

log = structlog.get_logger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    sched = None
    if not redis_enabled() and get_settings().local_scheduler:
        from app.local_scheduler import LocalScheduler

        sched = LocalScheduler()
        sched.start()
    yield
    if sched:
        sched.stop()


def create_app() -> FastAPI:
    s = get_settings()
    setup_logging(s.log_level)
    app = FastAPI(title="Better Mayak API", version="0.1.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=s.cors_origins,
        # The Chrome extension calls the API from chrome-extension://<id> origins.
        allow_origin_regex=r"^chrome-extension://[a-p]{32}$",
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["Authorization", "Content-Type"],
    )
    for r in (auth.router, products.router, keywords.router, observations.router, seller.router, store.router):
        app.include_router(r)

    @app.get("/health", tags=["health"])
    def health() -> JSONResponse:
        checks: dict[str, str] = {}
        try:
            with get_sessionmaker()() as session:
                session.execute(text("SELECT 1"))
            checks["db"] = "ok"
        except Exception as e:
            checks["db"] = f"error: {type(e).__name__}"
        if redis_enabled():
            try:
                get_redis().ping()
                checks["redis"] = "ok"
            except Exception as e:
                checks["redis"] = f"error: {type(e).__name__}"
        healthy = all(v == "ok" for v in checks.values())
        return JSONResponse({"status": "ok" if healthy else "degraded", **checks},
                            status_code=200 if healthy else 503)

    return app


app = create_app()
