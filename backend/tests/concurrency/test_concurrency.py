import asyncio
import random
from collections import Counter
from typing import Any
from uuid import uuid4

import httpx2

from app.ops.reconcile import run_once
from tests.helpers import PASSWORD

# All requests start together. 200 are on the wire at any moment, which stays below
# the default open-file limit on macOS and still far exceeds the server's 60 connections.
LIMITS = httpx2.Limits(max_connections=200)


class Api:
    def __init__(self, url: str) -> None:
        self.http = httpx2.AsyncClient(
            base_url=f"{url}/api/v1", limits=LIMITS, timeout=120, trust_env=False
        )

    async def register(self) -> dict[str, str]:
        body = {"email": f"{uuid4().hex}@example.com", "name": "Load", "password": PASSWORD}
        response = await self.http.post("/auth/register", json=body)
        headers = {"Authorization": f"Bearer {response.json()['access_token']}"}
        me = (await self.http.get("/me", headers=headers)).json()
        return {"id": me["id"], **headers}

    async def post(
        self, user: dict[str, str], path: str, body: dict[str, Any], key: str | None = None
    ) -> httpx2.Response:
        return await self.http.post(
            path,
            json=body,
            headers={
                "Authorization": user["Authorization"],
                "Idempotency-Key": key or uuid4().hex,
            },
        )

    async def wallet(self, user: dict[str, str]) -> int:
        headers = {"Authorization": user["Authorization"]}
        return int((await self.http.get("/wallet", headers=headers)).json()["balance_paise"])


def test_1000_simultaneous_transfers_conserve_money(server: str) -> None:
    rng = random.Random(42)
    opening = 10_000

    async def scenario() -> None:
        api = Api(server)
        async with api.http:
            users = [await api.register() for _ in range(8)]
            for user in users:
                await api.post(user, "/wallet/top-ups", {"amount_paise": opening})

            # Few accounts and random directions: heavy contention, A->B crossing B->A.
            # Amounts are large enough that some transfers must be refused.
            expected = Counter({user["id"]: opening for user in users})
            planned = []
            for _ in range(1000):
                sender, receiver = rng.sample(users, 2)
                planned.append((sender, receiver, rng.randint(1, 5_000)))
            responses = await asyncio.gather(
                *(
                    api.post(s, "/transfers", {"to_user_id": r["id"], "amount_paise": amount})
                    for s, r, amount in planned
                )
            )

            statuses = Counter(response.status_code for response in responses)
            assert set(statuses) == {201, 409}, statuses  # no deadlocks, timeouts or 500s
            for (sender, receiver, amount), response in zip(planned, responses, strict=True):
                if response.status_code == 201:
                    expected[sender["id"]] -= amount
                    expected[receiver["id"]] += amount

            actual = {user["id"]: await api.wallet(user) for user in users}
            assert actual == dict(expected)  # no lost updates
            assert sum(actual.values()) == opening * len(users)  # money is conserved
            assert min(actual.values()) >= 0

    asyncio.run(scenario())
    assert run_once().ok  # stored balances equal the sum of postings


def test_same_key_50_times_at_once_posts_once(server: str) -> None:
    async def scenario() -> None:
        api = Api(server)
        async with api.http:
            user = await api.register()
            responses = await asyncio.gather(
                *(
                    api.post(user, "/wallet/top-ups", {"amount_paise": 700}, key="same-key")
                    for _ in range(50)
                )
            )
            assert {response.status_code for response in responses} == {201}
            assert len({response.json()["entry_id"] for response in responses}) == 1
            replayed = Counter(r.headers["idempotent-replayed"] for r in responses)
            assert replayed == {"false": 1, "true": 49}
            assert await api.wallet(user) == 700

    asyncio.run(scenario())


def test_a_debt_cannot_be_settled_twice_at_once(server: str) -> None:
    """Different keys, so only the row locks protect against this."""

    async def scenario() -> None:
        api = Api(server)
        async with api.http:
            asha, ben = await api.register(), await api.register()
            group = (await api.post(asha, "/groups", {"name": "Trip"})).json()
            await api.post(ben, "/groups/join", {"invite_code": group["invite_code"]})
            path = f"/groups/{group['id']}"
            expense = {
                "description": "Cab",
                "amount_paise": 500,
                "paid_by": asha["id"],
                "split_type": "equal",
                "shares": [{"user_id": ben["id"]}],
            }
            await api.post(asha, f"{path}/expenses", expense)
            payment = {"from_user_id": ben["id"], "to_user_id": asha["id"], "amount_paise": 500}
            responses = await asyncio.gather(
                *(api.post(ben, f"{path}/settlements", payment) for _ in range(20))
            )
            assert Counter(r.status_code for r in responses) == {201: 1, 409: 19}

    asyncio.run(scenario())
