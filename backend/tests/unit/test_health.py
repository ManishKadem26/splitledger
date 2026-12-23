"""Health probe tests, with the database faked."""

from unittest.mock import create_autospec

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.db.session import get_session
from app.main import app


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


@pytest.fixture
def database_up(monkeypatch: pytest.MonkeyPatch) -> None:
    session = create_autospec(Session, instance=True)
    monkeypatch.setitem(app.dependency_overrides, get_session, lambda: session)


@pytest.fixture
def database_down(monkeypatch: pytest.MonkeyPatch) -> None:
    session = create_autospec(Session, instance=True)
    session.execute.side_effect = OperationalError("SELECT 1", {}, Exception("db-host refused"))
    monkeypatch.setitem(app.dependency_overrides, get_session, lambda: session)


@pytest.mark.usefixtures("database_down")
def test_live_does_not_depend_on_the_database(client: TestClient) -> None:
    response = client.get("/health/live")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@pytest.mark.usefixtures("database_up")
def test_ready_when_database_answers(client: TestClient) -> None:
    response = client.get("/health/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@pytest.mark.usefixtures("database_down")
def test_not_ready_when_database_is_down_and_no_details_leak(client: TestClient) -> None:
    response = client.get("/health/ready")

    assert response.status_code == 503
    assert response.json() == {"status": "unavailable"}
