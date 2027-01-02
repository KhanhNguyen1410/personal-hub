"""Review focus 3: one live trade per pair, enforced by the database, also under concurrency."""

import asyncio
import uuid
from datetime import UTC, datetime

import pytest
from builders import stored_signal
from sqlalchemy.ext.asyncio import AsyncEngine

from trading.adapters.db.trades import SqlTradeJournal, SqlTradeReader
from trading.domain.journal import TradeStatus
from trading.domain.risk import Rejected, RejectReason

pytestmark = pytest.mark.integration

NOW = datetime(2026, 3, 2, 3, 0, tzinfo=UTC)
ROUNDS = 20


async def test_second_live_trade_on_same_symbol_is_rejected_position_open(
    journal: SqlTradeJournal, engine: AsyncEngine
) -> None:
    first = await journal.open_signal(stored_signal(strategy="rsi_trend"), now=NOW)
    second = await journal.open_signal(stored_signal(strategy="breakout_retest"), now=NOW)

    assert isinstance(first, uuid.UUID)
    assert isinstance(second, Rejected)
    assert second.reason is RejectReason.POSITION_OPEN
    page = await SqlTradeReader(engine).list_recent(limit=10, status=None, symbol=None, after=None)
    assert sorted(t.status for t in page.items) == [
        TradeStatus.AWAITING_APPROVAL,
        TradeStatus.REJECTED_BY_RISK,
    ]
    loser = next(t for t in page.items if t.status is TradeStatus.REJECTED_BY_RISK)
    assert loser.reject_reason == "position_open"


async def test_concurrent_signals_on_same_symbol_leave_one_live_trade(
    journal: SqlTradeJournal, engine: AsyncEngine
) -> None:
    reader = SqlTradeReader(engine)
    for round_number in range(ROUNDS):
        symbol = f"R{round_number}-USDT-SWAP"

        results = await asyncio.gather(
            journal.open_signal(stored_signal(symbol=symbol, strategy="rsi_trend"), now=NOW),
            journal.open_signal(stored_signal(symbol=symbol, strategy="breakout_retest"), now=NOW),
        )

        page = await reader.list_recent(limit=10, status=None, symbol=symbol, after=None)
        assert sorted(t.status for t in page.items) == [
            TradeStatus.AWAITING_APPROVAL,
            TradeStatus.REJECTED_BY_RISK,
        ]
        assert sum(isinstance(r, uuid.UUID) for r in results) == 1


async def test_concurrent_identical_signals_share_one_trade(
    journal: SqlTradeJournal, engine: AsyncEngine
) -> None:
    # WATCH: vòng đầu còn đang mở kết nối nên năm lần ghi lệch nhau; từ vòng hai mới chạm nhau.
    reader = SqlTradeReader(engine)
    for round_number in range(ROUNDS):
        same = stored_signal(symbol=f"R{round_number}-USDT-SWAP")

        results = await asyncio.gather(*(journal.open_signal(same, now=NOW) for _ in range(5)))

        page = await reader.list_recent(limit=10, status=None, symbol=same.symbol, after=None)
        assert [t.status for t in page.items] == [TradeStatus.AWAITING_APPROVAL]
        assert results == [page.items[0].id] * 5


async def test_symbol_is_free_again_once_the_trade_is_terminal(journal: SqlTradeJournal) -> None:
    first = await journal.open_signal(stored_signal(candle_index=0), now=NOW)
    assert isinstance(first, uuid.UUID)
    await journal.transition(first, TradeStatus.DECLINED, event="approval", detail={}, now=NOW)

    second = await journal.open_signal(stored_signal(candle_index=1), now=NOW)

    assert isinstance(second, uuid.UUID)


async def test_retry_of_a_rejected_signal_returns_rejected_again(
    journal: SqlTradeJournal, engine: AsyncEngine
) -> None:
    await journal.open_signal(stored_signal(strategy="rsi_trend"), now=NOW)
    loser = stored_signal(strategy="breakout_retest")
    first = await journal.open_signal(loser, now=NOW)

    retry = await journal.open_signal(loser, now=NOW)  # the activity ran again

    assert isinstance(first, Rejected)
    assert isinstance(retry, Rejected)
    assert retry.reason is RejectReason.POSITION_OPEN
    page = await SqlTradeReader(engine).list_recent(limit=10, status=None, symbol=None, after=None)
    assert len(page.items) == 2


async def test_retry_of_the_live_signal_still_returns_its_id(journal: SqlTradeJournal) -> None:
    winner = stored_signal(strategy="rsi_trend")
    first = await journal.open_signal(winner, now=NOW)
    await journal.open_signal(stored_signal(strategy="breakout_retest"), now=NOW)

    retry = await journal.open_signal(winner, now=NOW)

    assert isinstance(first, uuid.UUID)
    assert retry == first
