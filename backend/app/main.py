"""Application entry point."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from prometheus_fastapi_instrumentator import Instrumentator

from app.api import auth, groups, health, wallet
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.core.middleware import RequestContextMiddleware
from app.core.problems import Problem, install_problem_handlers
from app.db.session import get_engine


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()  # bad configuration fails here, at startup
    configure_logging(settings.log_level)
    engine = get_engine()
    yield
    engine.dispose()


def create_app() -> FastAPI:
    app = FastAPI(
        title="SplitLedger",
        description=(
            "Double-entry payments ledger for shared expenses. All amounts are whole paise. "
            "Every POST that moves money needs an Idempotency-Key header."
        ),
        version="1.0.0",
        lifespan=lifespan,
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
        responses={
            "4XX": {
                "description": "Problem details (RFC 7807)",
                "content": {"application/problem+json": {}},
                "model": Problem,
            }
        },
    )
    install_problem_handlers(app)

    v1 = APIRouter(prefix="/api/v1")
    for router in (auth.router, groups.router, wallet.router):
        v1.include_router(router)
    app.include_router(v1)
    app.include_router(health.router)

    # /metrics is served next to the API but nginx does not forward it.
    Instrumentator(
        should_group_status_codes=False,
        excluded_handlers=["/health/.*", "/metrics"],
    ).instrument(app, latency_lowr_buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5)).expose(
        app, include_in_schema=False
    )

    # Added last, so it is outermost and also sees requests that fail elsewhere.
    app.add_middleware(RequestContextMiddleware)
    return app


app = create_app()
