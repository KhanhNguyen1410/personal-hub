"""Position arithmetic for kanban columns."""

from hypothesis import assume, given
from hypothesis import strategies as st

from learning.domain.ordering import GAP, position_between

BIGINT_SAFE = 2**62


@given(st.integers(-BIGINT_SAFE, BIGINT_SAFE), st.integers(-BIGINT_SAFE, BIGINT_SAFE))
def test_position_is_strictly_between_or_reports_no_room(a: int, b: int) -> None:
    before, after = sorted((a, b))
    assume(before < after)

    result = position_between(before, after)

    assert (result is None and after - before == 1) or (
        result is not None and before < result < after
    )


def test_first_last_and_empty_column_positions() -> None:
    assert position_between(None, None) == 0
    assert position_between(None, 10) == 10 - GAP
    assert position_between(10, None) == 10 + GAP


def test_neighbours_with_no_integer_between_them_report_no_room() -> None:
    assert position_between(7, 8) is None
    assert position_between(7, 7) is None
