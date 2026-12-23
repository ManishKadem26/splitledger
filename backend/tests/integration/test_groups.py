from typing import Any

from fastapi.testclient import TestClient

from tests.helpers import balances, equal_expense, make_group, register


def test_equal_expense_and_settle_up(client: TestClient) -> None:
    asha, ben, chitra = (register(client, name) for name in ("Asha", "Ben", "Chitra"))
    group = make_group(asha, ben, chitra)
    asha.post(f"/groups/{group}/expenses", equal_expense(asha, 10_000, asha, ben, chitra))

    after = balances(asha, group)
    assert sum(after.values()) == 0
    # Someone carries the extra paisa: Asha is owed 6666 or 6667.
    assert sorted(-after[p.id] for p in (ben, chitra)) in ([3333, 3333], [3333, 3334])

    for payment in ben.get(f"/groups/{group}")["suggested_payments"]:
        payer = ben if payment["from_user_id"] == ben.id else chitra
        payer.post(f"/groups/{group}/settlements", payment)
    assert set(balances(asha, group).values()) == {0}


def test_exact_and_percentage_splits(client: TestClient) -> None:
    asha, ben = register(client), register(client)
    group = make_group(asha, ben)
    base = {"description": "Trip", "amount_paise": 1_000, "paid_by": asha.id}
    exact = {
        **base,
        "split_type": "exact",
        "shares": [
            {"user_id": asha.id, "amount_paise": 400},
            {"user_id": ben.id, "amount_paise": 600},
        ],
    }
    percentage = {
        **base,
        "split_type": "percentage",
        "shares": [
            {"user_id": asha.id, "percentage": "66.67"},
            {"user_id": ben.id, "percentage": "33.33"},
        ],
    }
    asha.post(f"/groups/{group}/expenses", exact)
    asha.post(f"/groups/{group}/expenses", percentage)
    assert balances(asha, group)[ben.id] == -(600 + 333)

    exact["shares"][1]["amount_paise"] = 601  # type: ignore[index]
    problem = asha.post(f"/groups/{group}/expenses", exact, status=422)
    assert problem["type"].endswith("invalid-split")


def test_shares_must_fit_the_split_type(client: TestClient) -> None:
    asha = register(client)
    group = make_group(asha)
    good = equal_expense(asha, 100, asha)
    share = {"user_id": asha.id}
    cases: list[dict[str, Any]] = [
        {"shares": [share, share]},
        {"shares": []},
        {"split_type": "exact"},
        {"shares": [{**share, "amount_paise": 100}]},
        {"split_type": "percentage", "shares": [{**share, "percentage": "33.333"}]},
        {"note": "unknown field"},
    ]
    for bad in cases:
        asha.post(f"/groups/{group}/expenses", {**good, **bad}, status=422)


def test_outsiders_see_and_change_nothing(client: TestClient) -> None:
    asha, eve = register(client), register(client)
    group = make_group(asha)
    for path in ("", "/entries", "/audit"):
        eve.get(f"/groups/{group}{path}", status=404)
    eve.post(f"/groups/{group}/expenses", equal_expense(eve, 100, eve), status=404)
    asha.post(f"/groups/{group}/expenses", equal_expense(asha, 100, eve), status=400)
    eve.post("/groups/join", {"invite_code": "wrong"}, status=404)


def test_joining_twice_is_harmless(client: TestClient) -> None:
    asha = register(client)
    group = asha.post("/groups", {"name": "Trip"})
    again = asha.post("/groups/join", {"invite_code": group["invite_code"]}, status=200)
    assert len(again["members"]) == 1
    assert asha.get("/groups")[0]["member_count"] == 1


def test_settlement_cannot_exceed_the_debt(client: TestClient) -> None:
    asha, ben = register(client), register(client)
    group = make_group(asha, ben)
    asha.post(f"/groups/{group}/expenses", equal_expense(asha, 100, ben))
    pay = {"from_user_id": ben.id, "to_user_id": asha.id, "amount_paise": 101}

    problem = ben.post(f"/groups/{group}/settlements", pay, status=409)
    assert problem["type"].endswith("settlement-exceeds-debt")
    ben.post(f"/groups/{group}/settlements", {**pay, "amount_paise": 100})
    ben.post(f"/groups/{group}/settlements", {**pay, "amount_paise": 1}, status=409)


def test_only_the_two_people_involved_can_record_a_settlement(client: TestClient) -> None:
    asha, ben, chitra = register(client), register(client), register(client)
    group = make_group(asha, ben, chitra)
    asha.post(f"/groups/{group}/expenses", equal_expense(asha, 100, ben))
    pay = {"from_user_id": ben.id, "to_user_id": asha.id, "amount_paise": 50}

    chitra.post(f"/groups/{group}/settlements", pay, status=403)
    # Asha cannot spend from Ben's wallet, but can say that he paid her.
    asha.post(f"/groups/{group}/settlements", {**pay, "method": "wallet"}, status=403)
    asha.post(f"/groups/{group}/settlements", pay)


def test_wallet_settlement_moves_money_and_debt_together(client: TestClient) -> None:
    asha, ben = register(client), register(client)
    group = make_group(asha, ben)
    asha.post(f"/groups/{group}/expenses", equal_expense(asha, 100, ben))
    pay = {
        "from_user_id": ben.id,
        "to_user_id": asha.id,
        "amount_paise": 100,
        "method": "wallet",
    }
    ben.post(f"/groups/{group}/settlements", pay, status=409)  # empty wallet
    assert balances(ben, group)[ben.id] == -100

    ben.post("/wallet/top-ups", {"amount_paise": 150})
    entry = ben.post(f"/groups/{group}/settlements", pay)["entry_id"]
    assert (asha.wallet, ben.wallet) == (100, 50)
    assert set(balances(ben, group).values()) == {0}

    # The payer cannot pull the money back; the receiver can return it.
    ben.post(f"/groups/{group}/entries/{entry}/reversal", status=403)
    asha.post(f"/groups/{group}/entries/{entry}/reversal")
    assert (asha.wallet, ben.wallet) == (0, 150)
    assert balances(ben, group)[ben.id] == -100


def test_reversal_keeps_history_and_works_once(client: TestClient) -> None:
    asha, ben = register(client), register(client)
    group = make_group(asha, ben)
    entry = asha.post(f"/groups/{group}/expenses", equal_expense(asha, 100, asha, ben))["entry_id"]
    path = f"/groups/{group}/entries/{entry}/reversal"

    assert asha.get(f"/groups/{group}/entries")["items"][0]["can_reverse"]
    ben.post(path, status=403)
    reversal = asha.post(path)["entry_id"]
    assert asha.post(path, status=409)["type"].endswith("already-reversed")
    asha.post(f"/groups/{group}/entries/{reversal}/reversal", status=409)

    assert set(balances(asha, group).values()) == {0}
    newest, oldest = asha.get(f"/groups/{group}/entries")["items"]
    assert (newest["kind"], newest["reverses_entry_id"]) == ("reversal", entry)
    assert (oldest["kind"], oldest["reversed_by_entry_id"]) == ("expense", reversal)
    assert (oldest["total_paise"], oldest["paid_by"]) == (100, asha.id)
    assert not oldest["can_reverse"]


def test_audit_trail_records_who_what_and_which_request(client: TestClient) -> None:
    asha = register(client, "Asha")
    group = make_group(asha)
    entry = asha.post(f"/groups/{group}/expenses", equal_expense(asha, 100, asha))["entry_id"]
    asha.post(f"/groups/{group}/entries/{entry}/reversal")

    reversal, expense = asha.get(f"/groups/{group}/audit")["items"]
    assert (expense["action"], expense["actor_name"]) == ("expense", "Asha")
    assert expense["entry_id"] == entry
    assert expense["details"]["amount_paise"] == 100
    assert len(expense["request_id"]) == 32
    assert reversal["action"] == "reversal"
