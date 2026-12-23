from uuid import uuid4

from fastapi.testclient import TestClient

from tests.helpers import PASSWORD


def test_register_then_log_in_with_any_letter_case(client: TestClient) -> None:
    email = f"{uuid4().hex}@example.com"
    body = {"email": email, "name": "Asha", "password": PASSWORD}
    assert client.post("/api/v1/auth/register", json=body).status_code == 201
    assert client.post("/api/v1/auth/register", json=body).status_code == 409

    login = client.post("/api/v1/auth/login", json={"email": email.upper(), "password": PASSWORD})
    token = login.json()["access_token"]
    me = client.get("/api/v1/me", headers={"Authorization": f"Bearer {token}"}).json()
    assert (me["email"], me["name"]) == (email, "Asha")


def test_wrong_password_and_unknown_email_look_the_same(client: TestClient) -> None:
    email = f"{uuid4().hex}@example.com"
    client.post("/api/v1/auth/register", json={"email": email, "name": "A", "password": PASSWORD})

    def attempt(who: str) -> tuple[int, str]:
        response = client.post("/api/v1/auth/login", json={"email": who, "password": "wrong"})
        return response.status_code, response.json()["detail"]

    assert (
        attempt(email) == attempt("nobody@example.com") == (401, "Email or password is incorrect.")
    )
