"""Database engine and per-request session."""

from collections.abc import Iterator
from functools import lru_cache
from typing import Annotated

from fastapi import Depends
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session

from app.core.config import get_settings

# A stuck query or an abandoned transaction must not hold account locks forever.
_TIMEOUTS = (
    "-c lock_timeout=10s -c statement_timeout=15s -c idle_in_transaction_session_timeout=30s"
)


@lru_cache
def get_engine() -> Engine:
    """One engine, and so one connection pool, per worker process."""
    settings = get_settings()
    return create_engine(
        settings.database_url,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_timeout=15,
        pool_pre_ping=True,  # replace connections that died while idle
        connect_args={"connect_timeout": 3, "options": _TIMEOUTS},
    )


def get_session() -> Iterator[Session]:
    """Yield a session. Closing it rolls back anything not explicitly committed.

    A connection is taken from the pool on the first query, not here. Queries
    belong in endpoints, not in dependencies: FastAPI runs those on separate
    threads, and a request holding a connection while it waits for a thread can
    deadlock with threads that are waiting for a connection.
    """
    with Session(get_engine(), expire_on_commit=False) as session:
        yield session


SessionDep = Annotated[Session, Depends(get_session)]
