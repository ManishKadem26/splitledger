"""Settle a group's debts in as few payments as possible.

Finding the true minimum is NP-hard. If the members can be divided into k subsets
that each sum to zero, then n people need exactly n - k payments, so the problem is
to find the most zero-sum subsets. For small groups we search every subset with a
bitmask DP. Beyond EXACT_LIMIT we settle everyone as one set, which needs at most
n - 1 payments.
"""

from collections.abc import Mapping
from typing import NamedTuple
from uuid import UUID

EXACT_LIMIT = 12  # 2**12 subsets takes milliseconds; each extra member doubles it


class Payment(NamedTuple):
    from_user: UUID
    to_user: UUID
    amount: int


def simplify_debts(balances: Mapping[UUID, int]) -> list[Payment]:
    """Return payments that bring every balance to zero. Negative balances owe."""
    if sum(balances.values()) != 0:
        raise ValueError("Balances must sum to zero")

    people = sorted((user, amount) for user, amount in balances.items() if amount != 0)
    subsets = _zero_sum_subsets(people) if len(people) <= EXACT_LIMIT else [people]
    return [payment for subset in subsets for payment in _settle(subset)]


def _zero_sum_subsets(people: list[tuple[UUID, int]]) -> list[list[tuple[UUID, int]]]:
    """Partition people into the largest possible number of zero-sum subsets."""
    n = len(people)
    size = 1 << n
    sums = [0] * size
    # best[mask]: most zero-sum prefixes seen while adding mask's members one at a time.
    best = [0] * size
    last = [0] * size  # the member added last on that best path
    for mask in range(1, size):
        lowest = (mask & -mask).bit_length() - 1
        sums[mask] = sums[mask & (mask - 1)] + people[lowest][1]
        members = [i for i in range(n) if mask >> i & 1]
        last[mask] = max(members, key=lambda i: best[mask ^ (1 << i)])
        best[mask] = best[mask ^ (1 << last[mask])] + (sums[mask] == 0)

    # Walk back from "everyone". Each time the running sum is zero, a subset ends.
    subsets: list[list[tuple[UUID, int]]] = []
    mask = size - 1
    while mask:
        if sums[mask] == 0:
            subsets.append([])
        subsets[-1].append(people[last[mask]])
        mask ^= 1 << last[mask]
    return subsets


def _settle(people: list[tuple[UUID, int]]) -> list[Payment]:
    """Pair the largest debtor with the largest creditor until nothing is left.

    Every payment clears at least one person and the last one clears two, so this
    takes at most len(people) - 1 payments.
    """
    debtors = sorted(((-amount, user) for user, amount in people if amount < 0), reverse=True)
    creditors = sorted(((amount, user) for user, amount in people if amount > 0), reverse=True)
    payments = []
    while debtors:
        owed, debtor = debtors.pop(0)
        due, creditor = creditors.pop(0)
        amount = min(owed, due)
        payments.append(Payment(debtor, creditor, amount))
        if owed > amount:
            debtors.append((owed - amount, debtor))
            debtors.sort(reverse=True)
        if due > amount:
            creditors.append((due - amount, creditor))
            creditors.sort(reverse=True)
    return payments
