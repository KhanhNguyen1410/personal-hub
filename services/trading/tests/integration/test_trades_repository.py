"""`SqlTradeJournal` and `SqlTradeReader` on a real Postgres."""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from builders import SYMBOL, stored_signal
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from hub_common.temporal.time import business_date
from trading.adapters.db.trades import SqlTradeJournal, SqlTradeReader
from trading.domain.errors import InvalidTransition, TradeNotFound
from trading.domain.journal import TradeFields, TradeStatus
from trading.domain.risk import Rejected, RejectReason

pytestmark = pytest.mark.integration

NOW = datetime(2026, 3, 2, 3, 0, tzinfo=UTC)  # 10:00 on 2 March in Ho Chi Minh City


async def opened(journal: SqlTradeJournal, **kwargs: object) -> uuid.UUID:
    result = await journal.open_signal(stored_signal(**kwargs), now=NOW)  # type: ignore[arg-type]
    assert isinstance(result, uuid.UUID)
    return result


async def test_same_signal_twice_returns_same_trade_id(journal: SqlTradeJournal) -> None:
    first = await opened(journal)
    second = await opened(journal)

    assert first == second


async def test_open_signal_stores_levels_and_a_signal_event(
    journal: SqlTradeJournal, engine: AsyncEngine
) -> None:
    trade_id = await opened(journal)

    detail = await SqlTradeReader(engine).get(trade_id)

    assert detail.trade.status is TradeStatus.AWAITING_APPROVAL
    assert (detail.trade.entry_price, detail.trade.stop_loss) == (Decimal(100), Decimal(98))
    assert [e.kind for e in detail.events] == ["signal"]


async def test_numeric_columns_round_trip_decimal_exactly(
    journal: SqlTradeJournal, engine: AsyncEngine
) -> None:
    trade_id = await opened(journal)
    exact = Decimal("0.1234567890123456789")

    await journal.transition(
        trade_id,
        TradeStatus.PLACING,
        event="order",
        detail={},
        now=NOW,
        fields=TradeFields(qty=exact, fees=Decimal("0.0000001")),
    )

    trade = (await SqlTradeReader(engine).get(trade_id)).trade
    assert (trade.qty, trade.fees) == (exact, Decimal("0.0000001"))


async def test_transition_writes_event_in_same_transaction(
    journal: SqlTradeJournal, engine: AsyncEngine
) -> None:
    trade_id = await opened(journal)

    await journal.transition(
        trade_id, TradeStatus.DECLINED, event="approval", detail={"decision": "reject"}, now=NOW
    )

    detail = await SqlTradeReader(engine).get(trade_id)
    assert detail.trade.status is TradeStatus.DECLINED
    assert [(e.kind, dict(e.detail)) for e in detail.events][-1] == (
        "approval",
        {"decision": "reject"},
    )


async def test_refused_transition_changes_nothing(
    journal: SqlTradeJournal, engine: AsyncEngine
) -> None:
    trade_id = await opened(journal)
    await journal.transition(trade_id, TradeStatus.DECLINED, event="approval", detail={}, now=NOW)

    with pytest.raises(InvalidTransition):
        await journal.transition(trade_id, TradeStatus.OPEN, event="order", detail={}, now=NOW)

    detail = await SqlTradeReader(engine).get(trade_id)
    assert detail.trade.status is TradeStatus.DECLINED
    assert [e.kind for e in detail.events] == ["signal", "approval"]


async def test_transition_of_unknown_trade_raises(journal: SqlTradeJournal) -> None:
    with pytest.raises(TradeNotFound):
        await journal.transition(
            uuid.uuid4(), TradeStatus.PLACING, event="order", detail={}, now=NOW
        )


async def test_placing_stamps_opened_at_when_not_given(
    journal: SqlTradeJournal, engine: AsyncEngine
) -> None:
    trade_id = await opened(journal)

    await journal.transition(trade_id, TradeStatus.PLACING, event="order", detail={}, now=NOW)

    assert (await SqlTradeReader(engine).get(trade_id)).trade.opened_at == NOW


async def test_record_rejection_stores_a_terminal_row_with_reason(
    journal: SqlTradeJournal, engine: AsyncEngine
) -> None:
    rejected = Rejected(reason=RejectReason.DAILY_LOSS_LIMIT, detail="daily loss 400 >= 300")

    trade_id = await journal.record_rejection(stored_signal(), rejected, now=NOW)

    detail = await SqlTradeReader(engine).get(trade_id)
    assert detail.trade.status is TradeStatus.REJECTED_BY_RISK
    assert detail.trade.reject_reason == "daily_loss_limit"
    assert [e.kind for e in detail.events] == ["signal", "risk"]


async def test_live_trades_lists_only_trades_holding_the_symbol(journal: SqlTradeJournal) -> None:
    held = await opened(journal, symbol="BTCUSDT")
    gone = await opened(journal, symbol="ETHUSDT")
    await journal.transition(gone, TradeStatus.DECLINED, event="approval", detail={}, now=NOW)

    refs = await journal.live_trades()

    assert [(r.id, r.symbol, r.status) for r in refs] == [
        (held, "BTCUSDT", TradeStatus.AWAITING_APPROVAL)
    ]


async def test_live_trades_carry_when_the_trade_was_placed_for_the_orphan_sweep(
    journal: SqlTradeJournal,
) -> None:
    waiting = await opened(journal, symbol="ETHUSDT")
    placing = await opened(journal, symbol="BTCUSDT")
    await journal.transition(
        placing,
        TradeStatus.PLACING,
        event="order",
        detail={},
        now=NOW,
        fields=TradeFields(client_order_id=placing.hex),
    )

    refs = {r.id: r for r in await journal.live_trades()}

    assert refs[placing].opened_at == NOW  # stamped at `placing`, the sweep's clock
    assert refs[placing].client_order_id == placing.hex
    assert refs[waiting].opened_at is None
    assert refs[waiting].created_at == NOW  # the stale-approval sweep's clock


async def test_trades_today_counts_placed_trades_of_the_business_day(
    journal: SqlTradeJournal,
) -> None:
    today = await opened(journal, symbol="BTCUSDT")
    await opened(journal, symbol="ETHUSDT")  # still awaiting approval: not counted
    yesterday = await opened(journal, symbol="SOL-USDT-SWAP")
    await journal.transition(today, TradeStatus.PLACING, event="order", detail={}, now=NOW)
    await journal.transition(
        yesterday, TradeStatus.PLACING, event="order", detail={}, now=NOW - timedelta(days=1)
    )

    assert await journal.trades_today(business_date(NOW)) == 1


async def test_trades_today_uses_the_business_day_not_the_utc_day(
    journal: SqlTradeJournal,
) -> None:
    late = datetime(2026, 3, 2, 18, 0, tzinfo=UTC)  # 01:00 on 3 March in Ho Chi Minh City
    trade_id = await opened(journal)
    await journal.transition(trade_id, TradeStatus.PLACING, event="order", detail={}, now=late)

    assert await journal.trades_today(datetime(2026, 3, 3, tzinfo=UTC).date()) == 1
    assert await journal.trades_today(datetime(2026, 3, 2, tzinfo=UTC).date()) == 0


async def test_list_recent_is_newest_first_and_pages_with_a_cursor(
    journal: SqlTradeJournal, engine: AsyncEngine
) -> None:
    ids = []
    for index in range(5):
        result = await journal.open_signal(
            stored_signal(symbol=f"S{index}-USDT-SWAP"), now=NOW + timedelta(minutes=index)
        )
        assert isinstance(result, uuid.UUID)
        ids.append(result)
    reader = SqlTradeReader(engine)

    first = await reader.list_recent(limit=2, status=None, symbol=None, after=None)
    second = await reader.list_recent(limit=2, status=None, symbol=None, after=first.next)

    assert [t.id for t in first.items] == [ids[4], ids[3]]
    assert [t.id for t in second.items] == [ids[2], ids[1]]


async def test_list_recent_filters_by_status_and_symbol(
    journal: SqlTradeJournal, engine: AsyncEngine
) -> None:
    keep = await opened(journal, symbol=SYMBOL)
    other = await opened(journal, symbol="ETHUSDT")
    await journal.transition(other, TradeStatus.DECLINED, event="approval", detail={}, now=NOW)

    page = await SqlTradeReader(engine).list_recent(
        limit=10, status=TradeStatus.AWAITING_APPROVAL, symbol=SYMBOL, after=None
    )

    assert [t.id for t in page.items] == [keep]


async def test_trade_row_rejects_float_style_money_columns(engine: AsyncEngine) -> None:
    async with engine.connect() as conn:
        kinds = (
            (
                await conn.execute(
                    text(
                        "SELECT DISTINCT data_type FROM information_schema.columns "
                        "WHERE table_schema = 'trading' AND table_name = 'trades' "
                        "AND column_name IN ('entry_price', 'stop_loss', 'take_profit', 'qty', "
                        "'realized_pnl', 'fees')"
                    )
                )
            )
            .scalars()
            .all()
        )

    assert list(kinds) == ["numeric"]


async def test_record_event_adds_an_event_without_changing_status(
    journal: SqlTradeJournal, engine: AsyncEngine
) -> None:
    trade_id = await opened(journal)

    await journal.record_event(trade_id, event="risk", detail={"qty": "0.5"}, now=NOW)

    detail = await SqlTradeReader(engine).get(trade_id)
    assert detail.trade.status is TradeStatus.AWAITING_APPROVAL
    assert [(e.kind, dict(e.detail)) for e in detail.events][-1] == ("risk", {"qty": "0.5"})


async def test_record_event_of_unknown_trade_raises(journal: SqlTradeJournal) -> None:
    with pytest.raises(TradeNotFound):
        await journal.record_event(uuid.uuid4(), event="risk", detail={}, now=NOW)


async def test_status_of_reads_the_current_status(journal: SqlTradeJournal) -> None:
    trade_id = await opened(journal)
    await journal.transition(trade_id, TradeStatus.PLACING, event="order", detail={}, now=NOW)

    assert await journal.status_of(trade_id) is TradeStatus.PLACING


async def test_status_of_unknown_trade_raises(journal: SqlTradeJournal) -> None:
    with pytest.raises(TradeNotFound):
        await journal.status_of(uuid.uuid4())


async def test_rejecting_a_signal_that_already_waits_ends_that_row(
    journal: SqlTradeJournal, engine: AsyncEngine
) -> None:
    # `prepare_trade` retried after `open_signal` committed: the gate now says no (code review C9).
    trade_id = await opened(journal)
    rejected = Rejected(reason=RejectReason.DAILY_TRADE_LIMIT, detail="5 trades today")

    same = await journal.record_rejection(stored_signal(), rejected, now=NOW)

    detail = await SqlTradeReader(engine).get(trade_id)
    assert same == trade_id
    assert detail.trade.status is TradeStatus.REJECTED_BY_RISK
    assert detail.trade.reject_reason == "daily_trade_limit"
    assert [e.kind for e in detail.events] == ["signal", "risk"]
    assert await journal.live_trades() == []  # the pair is free again


async def test_rejecting_a_signal_whose_order_is_out_never_touches_that_row(
    journal: SqlTradeJournal,
) -> None:
    trade_id = await opened(journal)
    await journal.transition(trade_id, TradeStatus.PLACING, event="order", detail={}, now=NOW)
    rejected = Rejected(reason=RejectReason.DAILY_TRADE_LIMIT, detail="5 trades today")

    await journal.record_rejection(stored_signal(), rejected, now=NOW)

    assert await journal.status_of(trade_id) is TradeStatus.PLACING


async def test_live_trades_carry_the_planned_qty(journal: SqlTradeJournal) -> None:
    trade_id = await opened(journal)
    fields = TradeFields(qty=Decimal("0.05"))
    await journal.transition(
        trade_id, TradeStatus.PLACING, event="order", detail={}, now=NOW, fields=fields
    )

    [ref] = await journal.live_trades()

    assert ref.qty == Decimal("0.05")
