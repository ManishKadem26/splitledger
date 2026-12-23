"""Shared building blocks for tests that talk to a real database.

Ledger tables cannot be emptied, by design. Tests therefore never clean up: each one
creates its own users and groups and looks only at those.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from uuid import uuid4

from fastapi.testclient import TestClient

PASSWORD = "correct horse battery"


@dataclass
class Person:
    client: TestClient
    id: str
    token: str

    @property
    def headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}"}

    def get(self, path: str, status: int = 200) -> Any:
        response = self.client.get(f"/api/v1{path}", headers=self.headers)
        assert response.status_code == status, response.text
        return response.json()

    def post(
        self,
        path: str,
        body: Mapping[str, Any] | None = None,
        *,
        key: str | None = None,
        status: int = 201,
    ) -> Any:
        response = self.client.post(
            f"/api/v1{path}",
            json=body,
            headers={**self.headers, "Idempotency-Key": key or uuid4().hex},
        )
        assert response.status_code == status, response.text
        return response.json()

    @property
    def wallet(self) -> int:
        return int(self.get("/wallet")["balance_paise"])


def register(client: TestClient, name: str = "Asha") -> Person:
    response = client.post(
        "/api/v1/auth/register",
        json={"email": f"{uuid4().hex}@example.com", "name": name, "password": PASSWORD},
    )
    assert response.status_code == 201, response.text
    person = Person(client, "", response.json()["access_token"])
    person.id = person.get("/me")["id"]
    return person


def make_group(*people: Person) -> str:
    group = people[0].post("/groups", {"name": "Hostel 4"})
    for person in people[1:]:
        person.post("/groups/join", {"invite_code": group["invite_code"]}, status=200)
    return str(group["id"])


def balances(person: Person, group_id: str) -> dict[str, int]:
    group = person.get(f"/groups/{group_id}")
    return {member["user_id"]: member["balance_paise"] for member in group["members"]}


def equal_expense(paid_by: Person, amount: int, *people: Person) -> dict[str, Any]:
    return {
        "description": "Dinner",
        "amount_paise": amount,
        "paid_by": paid_by.id,
        "split_type": "equal",
        "shares": [{"user_id": person.id} for person in people],
    }
