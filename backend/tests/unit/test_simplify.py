from collections import Counter
from uuid import UUID

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.sharing.simplify import EXACT_LIMIT, simplify_debts


def balances(*amounts: int) -> dict[UUID, int]:
    return {UUID(int=i): amount for i, amount in enumerate(amounts, start=1)}


def test_a_chain_of_debts_collapses_into_one_payment() -> None:
    # A owes B 100 and B owes C 100, so B's balance is zero and A can pay C directly.
    payments = simplify_debts(balances(-100, 0, 100))

    assert [(p.from_user.int, p.to_user.int, p.amount) for p in payments] == [(1, 3, 100)]


def test_finds_the_minimum_where_the_greedy_method_does_not() -> None:
    # {9, -5, -4} and {8, -6, -2} each sum to zero: 2 + 2 = 4 payments.
    # Matching the largest amounts first mixes the two subsets and needs 5.
    assert len(simplify_debts(balances(9, 8, -6, -5, -4, -2))) == 4


def test_nothing_to_settle() -> None:
    assert simplify_debts({}) == []
    assert simplify_debts(balances(0, 0)) == []


def test_unbalanced_input_is_refused() -> None:
    with pytest.raises(ValueError, match="sum to zero"):
        simplify_debts(balances(1, 1))


@settings(deadline=None)
@given(st.lists(st.integers(-1_000_000, 1_000_000), max_size=EXACT_LIMIT + 8))
def test_payments_settle_everyone(amounts: list[int]) -> None:
    before = balances(*amounts, -sum(amounts))
    payments = simplify_debts(before)

    after = Counter(before)
    for payment in payments:
        assert payment.amount > 0
        assert before[payment.from_user] < 0 < before[payment.to_user]
        after[payment.from_user] += payment.amount
        after[payment.to_user] -= payment.amount
    assert not any(after.values())
    assert len(payments) <= max(0, sum(1 for b in before.values() if b) - 1)
