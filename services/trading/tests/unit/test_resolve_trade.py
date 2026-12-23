"""`ResolveTrade`: the operator ends a trade the exchange has no evidence about (code review C2)."""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from builders import stored_signal
from exchange_probe import ExchangeProbe
from fake_exchange import FakeExchange
from memory_trading import MemoryTradingState

from trading.adapters.temporal.cli import build_parser
from trading.application.resolve import ResolveTrade
from trading.domain.errors import ExchangeUnavailable, ResolveRefused
from trading.domain.journal import TradeStatus
from trading.domain.market import ClosedPnl, EntryOrder, PlacedOrder, Side

SYMBOL = "BTCUSDT"
NOW = datetime(2026, 12, 22, 3, 0, tzinfo=UTC)
QTY = Decimal("0.05")
LINK = "aa" * 16
S = TradeStatus


class World:
    def __init__(self) -> None:
        self.exchange = FakeExchange(clock=lambda: NOW)
        self.exchange.set_price(SYMBOL, Decimal(100000))
        self.probe = ExchangeProbe(self.exchange)
        self.journal = MemoryTradingState()

    def trade(self, status: TradeStatus = S.UNKNOWN) -> uuid.UUID:
        return self.journal.seed(
            status,
            signal=stored_signal(symbol=SYMBOL),
            client_order_id=LINK,
            opened_at=NOW - timedelta(hours=1),
            qty=QTY,
        )

    async def resolve(self, trade_id: uuid.UUID) -> Decimal | None:
        use_case = ResolveTrade(exchange=self.probe, journal=self.journal, clock=lambda: NOW)
        return await use_case(trade_id, reason="checked on the exchange")


@pytest.fixture
def world() -> World:
    return World()


async def test_a_trade_the_exchange_never_knew_is_closed_without_a_pnl(world: World) -> None:
    trade_id = world.trade()

    pnl = await world.resolve(trade_id)

    assert (pnl, world.journal.status(trade_id)) == (None, S.CLOSED)
    assert "realized_pnl" not in world.journal.fields(trade_id)
    kind, detail = world.journal.trades[trade_id].events[-1]
    assert (kind, detail["via"], detail["reason"]) == (
        "closed",
        "operator",
        "checked on the exchange",
    )


async def test_the_pnl_is_booked_when_the_exchange_has_the_whole_close(world: World) -> None:
    trade_id = world.trade(S.OPEN)
    world.exchange.book_pnl(
        ClosedPnl(
            symbol=SYMBOL,
            order_id="c1",
            closed_at=NOW - timedelta(minutes=1),
            qty=QTY,
            entry_price=Decimal(100000),
            exit_price=Decimal(99000),
            pnl=Decimal(-50),
        )
    )

    assert await world.resolve(trade_id) == Decimal(-50)
    assert world.journal.fields(trade_id)["realized_pnl"] == Decimal(-50)


async def test_refused_while_the_exchange_still_has_a_position(world: World) -> None:
    trade_id = world.trade()
    await world.exchange.place_entry(
        EntryOrder(
            symbol=SYMBOL,
            side=Side.BUY,
            qty=QTY,
            stop_loss=Decimal(99000),
            take_profit=Decimal(102000),
            client_order_id="b" * 32,
        )
    )

    with pytest.raises(ResolveRefused, match="position"):
        await world.resolve(trade_id)

    assert world.journal.status(trade_id) is S.UNKNOWN


@pytest.mark.parametrize("status", ["new", "partially_filled"])
async def test_refused_while_the_entry_may_still_fill(world: World, status: str) -> None:
    trade_id = world.trade()
    world.exchange._orders[LINK] = PlacedOrder(
        client_order_id=LINK,
        exchange_order_id="e1",
        status=status,  # type: ignore[arg-type]
        filled_qty=Decimal(0),
        avg_price=None,
    )

    with pytest.raises(ResolveRefused, match="entry order"):
        await world.resolve(trade_id)


@pytest.mark.parametrize("status", [S.PLACING, S.AWAITING_APPROVAL, S.CLOSED])
async def test_only_unknown_and_open_trades_can_be_resolved(
    world: World, status: TradeStatus
) -> None:
    trade_id = world.trade(status)

    with pytest.raises(ResolveRefused):
        await world.resolve(trade_id)

    assert world.journal.status(trade_id) is status


async def test_an_exchange_that_cannot_answer_changes_nothing(world: World) -> None:
    trade_id = world.trade()
    world.probe.fail_find = True

    with pytest.raises(ExchangeUnavailable):
        await world.resolve(trade_id)

    assert world.journal.status(trade_id) is S.UNKNOWN


def test_resolve_trade_takes_an_id_and_a_reason() -> None:
    args = build_parser().parse_args(["resolve-trade", "--trade-id", LINK, "--reason", "flat"])

    assert (args.command, args.trade_id, args.reason) == ("resolve-trade", uuid.UUID(LINK), "flat")
