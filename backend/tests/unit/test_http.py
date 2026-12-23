"""Cross-cutting HTTP behaviour: error format, request IDs, logs."""

import json
import logging

import pytest
from fastapi.testclient import TestClient

from app.core.logging import JsonFormatter
from app.db.session import get_session
from app.main import app


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


def test_validation_errors_are_problem_details_and_never_echo_input(client: TestClient) -> None:
    response = client.post(
        "/api/v1/auth/register", json={"email": "nope", "name": "A", "password": "s3cret"}
    )
    body = response.json()

    assert response.status_code == 422
    assert response.headers["content-type"] == "application/problem+json"
    assert body["type"] == "urn:splitledger:problem:validation-error"
    assert {error["field"] for error in body["errors"]} == {"email", "password"}
    assert "s3cret" not in response.text


def test_unknown_paths_are_problem_details(client: TestClient) -> None:
    response = client.get("/nope")

    assert response.status_code == 404
    assert response.json()["title"] == "Not Found"


def test_missing_token(client: TestClient) -> None:
    response = client.get("/api/v1/me")

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_request_id_is_kept_when_safe_and_replaced_when_not(client: TestClient) -> None:
    kept = client.get("/health/live", headers={"X-Request-ID": "my-request-1"})
    replaced = client.get("/health/live", headers={"X-Request-ID": 'x" injected'})

    assert kept.headers["x-request-id"] == "my-request-1"
    assert replaced.headers["x-request-id"] != 'x" injected'


def test_unexpected_errors_are_clean_logged_and_counted(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken() -> None:
        raise RuntimeError("secret detail")

    monkeypatch.setitem(app.dependency_overrides, get_session, broken)
    client = TestClient(app)
    response = client.post("/api/v1/auth/login", json={"email": "a@example.com", "password": "x"})

    assert response.status_code == 500
    assert "secret detail" not in response.text
    assert response.json()["request_id"] == response.headers["x-request-id"]
    assert "secret detail" in caplog.text
    metric = 'http_requests_total{handler="/api/v1/auth/login",method="POST",status="500"}'
    assert metric in client.get("/metrics").text


def test_log_lines_are_json() -> None:
    record = logging.LogRecord("app", logging.INFO, "", 0, "hello %s", ("world",), None)
    record.data = {"status": 200}

    line = json.loads(JsonFormatter().format(record))

    assert line["message"] == "hello world"
    assert line["status"] == 200
