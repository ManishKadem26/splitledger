from uuid import UUID

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.core.problems import InvalidSplitError
from app.sharing.splits import allocate, split_equal, split_exact, split_percentage

A, B, C = (UUID(int=i) for i in (1, 2, 3))
totals = st.integers(min_value=1, max_value=1_000_000_000)


def test_100_rupees_three_ways_totals_exactly_10000_paise() -> None:
    shares = split_equal(10_000, [A, B, C])

    assert shares == {A: 3334, B: 3333, C: 3333}
    assert sum(shares.values()) == 10_000


def test_equal_split_does_not_depend_on_the_order_sent() -> None:
    assert split_equal(100, [C, A, B]) == split_equal(100, [A, B, C])


def test_leftover_paisa_goes_to_whoever_lost_most_to_rounding() -> None:
    # Exact shares are 33.33 -> 33 and 66.67 -> 66, so the second person gets the paisa.
    assert allocate(100, [1, 2]) == [33, 67]


def test_one_paisa_between_three_people() -> None:
    assert split_equal(1, [A, B, C]) == {A: 1, B: 0, C: 0}


def test_percentages_that_do_not_divide_evenly() -> None:
    shares = split_percentage(9_999, {A: 3333, B: 3333, C: 3334})
    assert sum(shares.values()) == 9_999


def test_exact_shares_must_match_the_total() -> None:
    assert split_exact(100, {A: 60, B: 40}) == {A: 60, B: 40}
    with pytest.raises(InvalidSplitError, match="99 paise"):
        split_exact(100, {A: 60, B: 39})


def test_percentages_must_total_100() -> None:
    with pytest.raises(InvalidSplitError, match=r"99\.99"):
        split_percentage(100, {A: 5000, B: 4999})


@given(total=totals, users=st.sets(st.uuids(), min_size=1, max_size=100))
def test_equal_splits_always_sum_to_the_total(total: int, users: set[UUID]) -> None:
    shares = split_equal(total, list(users))

    assert sum(shares.values()) == total
    assert max(shares.values()) - min(shares.values()) <= 1


@given(total=totals, weights=st.lists(st.integers(0, 10_000), min_size=1, max_size=50))
def test_allocation_is_exact_and_never_off_by_a_whole_paisa(total: int, weights: list[int]) -> None:
    if sum(weights) == 0:
        return
    shares = allocate(total, weights)

    assert sum(shares) == total
    for share, weight in zip(shares, weights, strict=True):
        # |share - total * weight / sum| < 1, in whole numbers.
        assert abs(share * sum(weights) - total * weight) < sum(weights)
