"""Turn a total and a split rule into shares that add up exactly. No I/O, no floats."""

from collections.abc import Mapping, Sequence
from uuid import UUID

from app.core.problems import InvalidSplitError

FULL_PERCENTAGE = 10_000  # 100.00%, in hundredths of a percent


def allocate(total: int, weights: Sequence[int]) -> list[int]:
    """Divide total paise in proportion to weights, using the largest-remainder method.

    Everyone first gets their share rounded down. The few paise left over go, one
    each, to whoever lost most to rounding, with ties going to the earliest. The
    result always sums to total, and no share is off by a full paisa.
    """
    weight_sum = sum(weights)
    if total <= 0 or weight_sum <= 0 or min(weights) < 0:
        raise ValueError("Total and weights must be positive")

    shares = [total * weight // weight_sum for weight in weights]
    remainders = [total * weight % weight_sum for weight in weights]
    left_over = total - sum(shares)
    by_remainder = sorted(range(len(weights)), key=lambda i: -remainders[i])
    for i in by_remainder[:left_over]:
        shares[i] += 1
    return shares


def split_equal(total: int, users: Sequence[UUID]) -> dict[UUID, int]:
    # Sorted, so the result does not depend on the order the client sent.
    ordered = sorted(users)
    return dict(zip(ordered, allocate(total, [1] * len(ordered)), strict=True))


def split_exact(total: int, amounts: Mapping[UUID, int]) -> dict[UUID, int]:
    if (actual := sum(amounts.values())) != total:
        raise InvalidSplitError(f"The shares add up to {actual} paise, but the total is {total}.")
    return dict(amounts)


def split_percentage(total: int, basis_points: Mapping[UUID, int]) -> dict[UUID, int]:
    if (actual := sum(basis_points.values())) != FULL_PERCENTAGE:
        raise InvalidSplitError(f"The percentages add up to {actual / 100:.2f}, not 100.")
    ordered = sorted(basis_points)
    shares = allocate(total, [basis_points[user] for user in ordered])
    return dict(zip(ordered, shares, strict=True))
