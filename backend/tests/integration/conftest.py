from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db.session import get_engine
from app.main import app


@pytest.fixture(scope="session")
def client(database: None) -> TestClient:
    # Not used as a context manager, so app startup does not replace pytest's logging.
    return TestClient(app)


@pytest.fixture
def session(database: None) -> Iterator[Session]:
    with Session(get_engine(), expire_on_commit=False) as session:
        yield session
