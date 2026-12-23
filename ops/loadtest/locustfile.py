"""Load test: students using the app at the same time.

From backend/, with the system running and DEMO_WALLET_ENABLED=true:

    uv run --group load locust -f ../ops/loadtest/locustfile.py --headless \\
        --host http://localhost:8000 --users 100 --spawn-rate 10 --run-time 2m

Use port 8000, the API itself. Port 8080 goes through nginx, which limits sign-ups.
The test adds users and pretend money, so never point it at a real deployment.
"""

import random
from uuid import uuid4

from locust import HttpUser, between, task

HEAD_COUNT = 5
wallets: list[str] = []  # user IDs to send money to


class Student(HttpUser):
    wait_time = between(0.1, 0.5)

    def on_start(self) -> None:
        self.headers = {}
        token = self.sign_up()
        self.headers = {"Authorization": f"Bearer {token}"}
        self.id = self.client.get("/api/v1/me", headers=self.headers).json()["id"]
        wallets.append(self.id)
        self.move_money("/wallet/top-ups", {"amount_paise": 1_000_000})
        group = self.client.post(
            "/api/v1/groups", json={"name": "Load test"}, headers=self.headers
        ).json()
        self.group_id = group["id"]
        for _ in range(HEAD_COUNT - 1):
            friend = {"Authorization": f"Bearer {self.sign_up()}"}
            joined = self.client.post(
                "/api/v1/groups/join",
                json={"invite_code": group["invite_code"]},
                headers=friend,
            ).json()
        self.members = [member["user_id"] for member in joined["members"]]

    def sign_up(self) -> str:
        body = {
            "email": f"{uuid4().hex}@example.com",
            "name": "Load test",
            "password": "load test password",
        }
        return self.client.post("/api/v1/auth/register", json=body).json()[
            "access_token"
        ]

    def move_money(self, path: str, body: dict, name: str | None = None) -> None:
        self.client.post(
            f"/api/v1{path}",
            json=body,
            headers={**self.headers, "Idempotency-Key": uuid4().hex},
            name=name and f"/api/v1{name}",
        )

    @task(5)
    def read_group(self) -> None:
        self.client.get(
            f"/api/v1/groups/{self.group_id}",
            headers=self.headers,
            name="/api/v1/groups/{id}",
        )

    @task(3)
    def read_history(self) -> None:
        self.client.get(
            f"/api/v1/groups/{self.group_id}/entries",
            headers=self.headers,
            name="/api/v1/groups/{id}/entries",
        )

    @task(3)
    def add_expense(self) -> None:
        self.move_money(
            f"/groups/{self.group_id}/expenses",
            {
                "description": "Mess bill",
                "amount_paise": random.randint(100, 100_000),
                "paid_by": random.choice(self.members),
                "split_type": "equal",
                "shares": [{"user_id": member} for member in self.members],
            },
            name="/groups/{id}/expenses",
        )

    @task(4)
    def transfer(self) -> None:
        others = [wallet for wallet in wallets if wallet != self.id]
        if others:
            self.move_money(
                "/transfers",
                {
                    "to_user_id": random.choice(others),
                    "amount_paise": random.randint(1, 500),
                },
            )
