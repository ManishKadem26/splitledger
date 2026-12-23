"""Settings and the database for the whole test run.

Integration and concurrency tests need a real Postgres. By default testcontainers
starts one in Docker. To use a server you already have, set TEST_POSTGRES=1 along with
the usual POSTGRES_* variables. Use an empty database: the ledger tables cannot be
cleaned up afterwards.
"""

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config

from app.core.config import get_settings
from app.db.session import get_engine

BACKEND = Path(__file__).parent.parent

# Settings are read on first use, so setting these after the imports is early enough.
os.environ.setdefault("POSTGRES_HOST", "unused-in-unit-tests")
os.environ.setdefault("POSTGRES_USER", "test")
os.environ.setdefault("POSTGRES_PASSWORD", "test")
os.environ.setdefault("POSTGRES_DB", "test")
os.environ["ENVIRONMENT"] = "test"
os.environ["JWT_SECRET"] = "test-secret-test-secret-test-secret"
os.environ["DEMO_WALLET_ENABLED"] = "true"


@pytest.fixture(scope="session")
def database() -> Iterator[None]:
    if os.environ.get("TEST_POSTGRES"):
        _migrate()
        yield
        get_engine().dispose()
        return

    from testcontainers.community.postgres import PostgresContainer

    with PostgresContainer("postgres:16-alpine") as postgres:
        os.environ["POSTGRES_HOST"] = postgres.get_container_host_ip()
        os.environ["POSTGRES_PORT"] = str(postgres.get_exposed_port(5432))
        os.environ["POSTGRES_USER"] = postgres.username
        os.environ["POSTGRES_PASSWORD"] = postgres.password
        os.environ["POSTGRES_DB"] = postgres.dbname
        get_settings.cache_clear()
        get_engine.cache_clear()
        _migrate()
        yield
        get_engine().dispose()


def _migrate() -> None:
    command.upgrade(Config(BACKEND / "alembic.ini"), "head")
