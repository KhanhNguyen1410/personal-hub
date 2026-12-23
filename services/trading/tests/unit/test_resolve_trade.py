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
from trading.domain.market import ClosedPnl, EntryOrder, OrderStatus, PlacedOrder, Side

SYMBOL = "BTCUSDT"
NOW = datetime(2026, 12, 22, 3, 0, tzinfo=UTC)
QTY = Decimal("0.05")
LINK = "aa" * 16
S = TradeStatus
CLOSE = ClosedPnl(
    symbol=SYMBOL,
    order_id="c1",
    closed_at=NOW - timedelta(minutes=1),
    qty=QTY,
    entry_price=Decimal(100000),
    exit_price=Decimal(99000),
    pnl=Decimal(-50),
)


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

    def entry(self, status: OrderStatus, filled: Decimal) -> None:
        """The exchange knows the trade's own entry order."""
        self.exchange._orders[LINK] = PlacedOrder(
            client_order_id=LINK,
            exchange_order_id="e1",
            status=status,
            filled_qty=filled,
            avg_price=None,
        )

    async def resolve(
        self,
        trade_id: uuid.UUID,
        *,
        reason: str = "checked on the exchange",
        without_pnl: bool = False,
    ) -> Decimal | None:
        use_case = ResolveTrade(exchange=self.probe, journal=self.journal, clock=lambda: NOW)
        return await use_case(trade_id, reason=reason, without_pnl=without_pnl)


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
    world.exchange.book_pnl(CLOSE)

    assert await world.resolve(trade_id) == Decimal(-50)
    assert world.journal.fields(trade_id)["realized_pnl"] == Decimal(-50)


async def test_an_unknown_trade_that_filled_gets_its_pnl(world: World) -> None:
    trade_id = world.trade()
    world.entry("filled", QTY)
    world.exchange.book_pnl(CLOSE)

    assert await world.resolve(trade_id) == Decimal(-50)


async def test_the_pnl_of_someone_elses_close_is_not_booked(world: World) -> None:
    trade_id = world.trade()  # the exchange never knew its entry
    world.exchange.book_pnl(CLOSE)

    assert await world.resolve(trade_id) is None
    assert "realized_pnl" not in world.journal.fields(trade_id)


@pytest.mark.parametrize("status", [S.OPEN, S.UNKNOWN])
async def test_a_filled_trade_is_refused_until_its_close_is_published(
    world: World, status: TradeStatus
) -> None:
    trade_id = world.trade(status)
    world.entry("filled", QTY)

    with pytest.raises(ResolveRefused, match="try again later"):
        await world.resolve(trade_id)

    assert world.journal.status(trade_id) is status


async def test_an_open_trade_can_be_closed_without_a_pnl_on_purpose(world: World) -> None:
    trade_id = world.trade(S.OPEN)

    assert await world.resolve(trade_id, without_pnl=True) is None

    assert world.journal.status(trade_id) is S.CLOSED
    _, detail = world.journal.trades[trade_id].events[-1]
    assert (detail["without_pnl"], detail["pnl"]) == ("true", "unknown")


async def test_a_published_pnl_is_booked_even_when_going_without_was_allowed(world: World) -> None:
    trade_id = world.trade(S.OPEN)
    world.exchange.book_pnl(CLOSE)

    assert await world.resolve(trade_id, without_pnl=True) == Decimal(-50)


@pytest.mark.parametrize("reason", ["", "  \t"])
async def test_a_blank_reason_is_refused(world: World, reason: str) -> None:
    trade_id = world.trade()

    with pytest.raises(ResolveRefused, match="reason"):
        await world.resolve(trade_id, reason=reason)

    assert world.journal.status(trade_id) is S.UNKNOWN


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
async def test_refused_while_the_entry_may_still_fill(world: World, status: OrderStatus) -> None:
    trade_id = world.trade()
    world.entry(status, Decimal(0))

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
    assert args.without_pnl is False


@pytest.mark.parametrize("reason", ["", "   "])
def test_the_command_refuses_a_blank_reason(
    reason: str, capsys: pytest.CaptureFixture[str]
) -> None:
    # `make trading-resolve id=...` without `reason` passes an empty string.
    with pytest.raises(SystemExit) as stopped:
        build_parser().parse_args(["resolve-trade", "--trade-id", LINK, "--reason", reason])

    assert stopped.value.code == 2
    assert "reason" in capsys.readouterr().err
