from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from tests.helpers import register


def test_transfer_moves_money(client: TestClient) -> None:
    asha, ben = register(client), register(client)
    asha.post("/wallet/top-ups", {"amount_paise": 10_000})
    asha.post("/transfers", {"to_user_id": ben.id, "amount_paise": 2_500, "description": "Chai"})

    assert (asha.wallet, ben.wallet) == (7_500, 2_500)
    history = asha.get("/wallet/history")["items"]
    assert [(line["description"], line["amount_paise"]) for line in history] == [
        ("Chai", -2_500),
        ("Demo top-up", 10_000),
    ]


def test_overdraft_is_refused_and_changes_nothing(client: TestClient) -> None:
    asha, ben = register(client), register(client)
    asha.post("/wallet/top-ups", {"amount_paise": 100})

    problem = asha.post("/transfers", {"to_user_id": ben.id, "amount_paise": 101}, status=409)

    assert problem["type"].endswith("insufficient-funds")
    assert (asha.wallet, ben.wallet) == (100, 0)


@pytest.mark.parametrize("amount", [0, -1, 1.5, 100.0, "100", True, 10**12, None])
def test_amounts_must_be_positive_whole_paise(client: TestClient, amount: object) -> None:
    asha = register(client)
    asha.post("/wallet/top-ups", {"amount_paise": amount}, status=422)


def test_transfer_to_self_or_nobody(client: TestClient) -> None:
    asha = register(client)
    asha.post("/transfers", {"to_user_id": asha.id, "amount_paise": 1}, status=400)
    asha.post("/transfers", {"to_user_id": str(uuid4()), "amount_paise": 1}, status=404)


def test_top_up_is_refused_when_the_demo_wallet_is_off(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    asha = register(client)
    monkeypatch.setattr(get_settings(), "demo_wallet_enabled", False)
    asha.post("/wallet/top-ups", {"amount_paise": 100}, status=403)


def test_history_pages_do_not_overlap(client: TestClient) -> None:
    asha = register(client)
    for amount in range(1, 6):
        asha.post("/wallet/top-ups", {"amount_paise": amount})

    seen, cursor = [], ""
    while cursor is not None:
        page = asha.get(f"/wallet/history?limit=2{cursor and f'&cursor={cursor}'}")
        seen += [line["amount_paise"] for line in page["items"]]
        cursor = page["next_cursor"]
    assert seen == [5, 4, 3, 2, 1]
