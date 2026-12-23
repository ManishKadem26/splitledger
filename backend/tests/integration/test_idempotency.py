from uuid import uuid4

from fastapi.testclient import TestClient

from tests.helpers import register


def test_retry_returns_the_original_result(client: TestClient) -> None:
    asha, key = register(client), uuid4().hex
    first = asha.post("/wallet/top-ups", {"amount_paise": 100}, key=key)
    second = asha.post("/wallet/top-ups", {"amount_paise": 100}, key=key)

    assert first == second
    assert asha.wallet == 100


def test_same_key_with_a_different_request_is_refused(client: TestClient) -> None:
    asha, ben, key = register(client), register(client), uuid4().hex
    asha.post("/wallet/top-ups", {"amount_paise": 100}, key=key)

    problem = asha.post("/wallet/top-ups", {"amount_paise": 200}, key=key, status=422)
    assert problem["type"].endswith("idempotency-key-reused")
    asha.post("/transfers", {"to_user_id": ben.id, "amount_paise": 100}, key=key, status=422)
    assert asha.wallet == 100


def test_keys_belong_to_one_user(client: TestClient) -> None:
    asha, ben, key = register(client), register(client), uuid4().hex
    a = asha.post("/wallet/top-ups", {"amount_paise": 100}, key=key)
    b = ben.post("/wallet/top-ups", {"amount_paise": 100}, key=key)
    assert a["entry_id"] != b["entry_id"]


def test_a_failed_request_does_not_use_up_its_key(client: TestClient) -> None:
    asha, ben, key = register(client), register(client), uuid4().hex
    body = {"to_user_id": ben.id, "amount_paise": 100}
    asha.post("/transfers", body, key=key, status=409)
    asha.post("/wallet/top-ups", {"amount_paise": 100})
    asha.post("/transfers", body, key=key)
    assert ben.wallet == 100


def test_the_key_is_required(client: TestClient) -> None:
    asha = register(client)
    response = client.post(
        "/api/v1/wallet/top-ups", json={"amount_paise": 100}, headers=asha.headers
    )
    assert response.status_code == 422
    assert response.json()["errors"][0]["field"] == "idempotency-key"
