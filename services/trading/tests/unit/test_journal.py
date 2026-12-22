"""The trade lifecycle table (plan decision #12) as pure data."""

import pytest

from trading.domain.journal import LIVE_STATUSES, TradeStatus, can_transition

S = TradeStatus

ALLOWED = [
    (S.AWAITING_APPROVAL, S.DECLINED),
    (S.AWAITING_APPROVAL, S.CANCELLED_STALE),
    (S.AWAITING_APPROVAL, S.REJECTED_BY_RISK),
    (S.AWAITING_APPROVAL, S.PLACING),
    (S.PLACING, S.OPEN),
    (S.PLACING, S.FAILED),
    (S.PLACING, S.UNKNOWN),
    (S.OPEN, S.CLOSED),
    (S.OPEN, S.UNKNOWN),
    (S.UNKNOWN, S.OPEN),
    (S.UNKNOWN, S.CLOSED),
]


@pytest.mark.parametrize(("src", "dst"), ALLOWED)
def test_listed_transitions_are_allowed(src: TradeStatus, dst: TradeStatus) -> None:
    assert can_transition(src, dst)


def test_every_other_transition_is_refused() -> None:
    allowed = set(ALLOWED)

    refused = [
        (src, dst)
        for src in S
        for dst in S
        if (src, dst) not in allowed and can_transition(src, dst)
    ]

    assert refused == []


def test_transition_table_rejects_closed_to_open() -> None:
    assert not can_transition(S.CLOSED, S.OPEN)


@pytest.mark.parametrize("terminal", [S.REJECTED_BY_RISK, S.DECLINED, S.CANCELLED_STALE, S.FAILED])
def test_terminal_statuses_never_move_on(terminal: TradeStatus) -> None:
    assert not any(can_transition(terminal, dst) for dst in S)


def test_live_statuses_are_the_ones_that_hold_the_symbol() -> None:
    assert {S.AWAITING_APPROVAL, S.PLACING, S.OPEN, S.UNKNOWN} == LIVE_STATUSES
