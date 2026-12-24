"""The paper account on a real Postgres: every double write must end as one."""

import asyncio
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from builders import limits
from contract_harness import ENTRY, SYMBOL
from fake_exchange import FakeExchange
from sqlalchemy import event, func, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncEngine

from hub_common.db import DatabaseSettings, create_database_engine
from trading.adapters.db.paper import SqlPaperStore
from trading.adapters.db.tables import paper_orders, paper_positions
from trading.application.paper import UNAVAILABLE_CODE, PaperExchange
from trading.domain.errors import (
    NO_POSITION_CODE,
    ExchangeRejected,
    ExchangeUnavailable,
    OrderOutcomeUnknown,
)
from trading.domain.market import PlacedOrder, Side
from trading.domain.paper import POSITION_OPEN_CODE

pytestmark = pytest.mark.integration

EQUITY = Decimal(10000)
NOW = datetime(2026, 12, 23, 12, 0, 30, tzinfo=UTC)
PRICE = Decimal(97000)
ETH = "ETHUSDT"
ETH_ENTRY = replace(
    ENTRY,
    symbol=ETH,
    side=Side.SELL,
    qty=Decimal(1),
    stop_loss=Decimal(3100),
    take_profit=Decimal(2800),
    client_order_id="hubeth0001",
)


@pytest.fixture
def market() -> FakeExchange:
    return FakeExchange(clock=lambda: NOW, prices={SYMBOL: PRICE, ETH: Decimal(3000)})


class FlakyMarket(FakeExchange):
    """The same prices, after the first `failures` price reads fail."""

    def __init__(self, source: FakeExchange, *, failures: int) -> None:
        super().__init__(clock=source.clock, prices=source.prices)
        self.failures = failures

    async def last_price(self, symbol: str) -> Decimal:
        if self.failures:
            self.failures -= 1
            msg = "blip"
            raise ExchangeUnavailable(msg)
        return self.prices[symbol]


class MeetingMarket(FakeExchange):
    """Answers a price only once both pairs have been asked for one."""

    def __init__(self, source: object) -> None:
        assert isinstance(source, FakeExchange)
        super().__init__(clock=source.clock, prices=source.prices)
        self.both = asyncio.Barrier(2)

    async def last_price(self, symbol: str) -> Decimal:
        await self.both.wait()
        return self.prices[symbol]


Build = Callable[[], PaperExchange]


@pytest.fixture
def build(engine: AsyncEngine, market: FakeExchange) -> Build:
    """A new `PaperExchange` on the same database: another process."""
    return lambda: PaperExchange(
        market=market,
        store=SqlPaperStore(engine, starting_equity=EQUITY),
        limits=limits(),
        clock=lambda: NOW,
    )


async def count(engine: AsyncEngine, table: Any) -> int:
    async with engine.connect() as conn:
        return int(await conn.scalar(select(func.count()).select_from(table)) or 0)


async def test_the_account_starts_once_with_the_starting_equity(
    engine: AsyncEngine, build: Build
) -> None:
    first = await build().equity()
    other = SqlPaperStore(engine, starting_equity=Decimal(5))

    assert first.equity == first.available == EQUITY
    assert (await other.account()).cash == EQUITY


async def test_two_entries_on_a_pair_at_the_same_time_open_one_position(
    engine: AsyncEngine, build: Build
) -> None:
    orders = [replace(ENTRY, client_order_id=f"hubrace{i}") for i in range(5)]

    results = await asyncio.gather(
        *(build().place_entry(o) for o in orders), return_exceptions=True
    )

    placed = [r for r in results if isinstance(r, PlacedOrder)]
    refused = [r for r in results if isinstance(r, ExchangeRejected)]
    assert (len(placed), len(refused)) == (1, 4)
    assert {r.code for r in refused} == {POSITION_OPEN_CODE}
    assert await count(engine, paper_positions) == 1


async def test_the_same_entry_id_again_answers_the_first_order(
    engine: AsyncEngine, build: Build, market: FakeExchange
) -> None:
    first = await build().place_entry(ENTRY)
    market.set_price(SYMBOL, PRICE + 100)

    again = await asyncio.gather(*(build().place_entry(ENTRY) for _ in range(3)))

    assert again == [first] * 3
    assert await count(engine, paper_positions) == 1
    assert await count(engine, paper_orders) == 1


async def test_the_same_entry_id_after_the_close_opens_nothing(
    engine: AsyncEngine, build: Build
) -> None:
    first = await build().place_entry(ENTRY)
    await build().close_position(SYMBOL, "hubclose1")

    assert await build().place_entry(ENTRY) == first
    assert await build().positions() == []
    assert await count(engine, paper_positions) == 1


async def test_two_closes_at_the_same_time_change_the_cash_once(
    build: Build, market: FakeExchange
) -> None:
    await build().place_entry(ENTRY)
    market.set_price(SYMBOL, Decimal(98000))

    results = await asyncio.gather(
        *(build().close_position(SYMBOL, f"hubclose{i}") for i in range(4)),
        return_exceptions=True,
    )

    refused = [r for r in results if isinstance(r, ExchangeRejected)]
    assert len([r for r in results if isinstance(r, PlacedOrder)]) == 1
    assert [r.code for r in refused] == [NO_POSITION_CODE] * 3
    [booked] = await build().closed_pnl(SYMBOL, since=NOW)
    # Slippage 0.0002 against us on both legs, taker fee 0.0005 on both notionals.
    entry, exit_ = PRICE * Decimal("1.0002"), Decimal(98000) * Decimal("0.9998")
    pnl = (exit_ - entry) * ENTRY.qty - (entry + exit_) * ENTRY.qty * Decimal("0.0005")
    assert (booked.entry_price, booked.exit_price, booked.pnl) == (entry, exit_, pnl)
    assert (await build().equity()).equity == EQUITY + pnl


async def test_a_short_profits_from_a_fall(build: Build, market: FakeExchange) -> None:
    await build().place_entry(ETH_ENTRY)
    market.set_price(ETH, Decimal(2900))

    [held] = await build().positions()
    placed = await build().close_position(ETH, "hubclose1")

    assert (held.side, held.mark_price) == (Side.SELL, Decimal(2900))
    assert held.unrealized_pnl == Decimal(3000) * Decimal("0.9998") - 2900
    assert placed.avg_price == Decimal(2900) * Decimal("1.0002")
    assert (await build().equity()).equity > EQUITY


async def test_leverage_lowers_the_margin_an_entry_holds(build: Build) -> None:
    exchange = build()
    await exchange.set_leverage(SYMBOL, 2)
    await exchange.set_leverage(SYMBOL, 3)

    await exchange.place_entry(ENTRY)

    balance = await exchange.equity()
    margin = PRICE * Decimal("1.0002") * ENTRY.qty / 3
    assert abs(balance.available - (EQUITY - margin)) < Decimal("0.0000001")


async def test_find_order_answers_entries_and_closes_of_that_pair_only(build: Build) -> None:
    placed = await build().place_entry(ENTRY)
    closed = await build().close_position(SYMBOL, "hubclose1")

    assert await build().find_order(SYMBOL, ENTRY.client_order_id) == placed
    assert await build().find_order(SYMBOL, "hubclose1") == closed
    assert await build().find_order(ETH, ENTRY.client_order_id) is None


async def test_closed_pnl_includes_the_very_moment_of_since(build: Build) -> None:
    await build().place_entry(ENTRY)
    await build().close_position(SYMBOL, "hubclose1")

    assert len(await build().closed_pnl(SYMBOL, since=NOW)) == 1
    assert await build().closed_pnl(SYMBOL, since=NOW + timedelta(microseconds=1)) == []
    assert await build().closed_pnl(ETH, since=NOW) == []


async def test_a_flat_account_needs_no_price(build: Build, market: FakeExchange) -> None:
    market.market_down = {SYMBOL, ETH}

    assert await build().positions() == []
    assert (await build().equity()).equity == EQUITY
    assert await build().cancel_all() == 0


async def test_no_price_places_nothing_and_says_so(
    engine: AsyncEngine, build: Build, market: FakeExchange
) -> None:
    market.market_down = {SYMBOL}

    # Not `ExchangeUnavailable`: the workflow would look for an order that cannot exist.
    with pytest.raises(ExchangeRejected) as refused:
        await build().place_entry(ENTRY)

    assert refused.value.code == UNAVAILABLE_CODE
    assert await count(engine, paper_orders) == 0


async def test_an_entry_is_as_late_as_the_later_of_the_two_clocks(
    engine: AsyncEngine, build: Build
) -> None:
    # A laptop that slept is behind: minutes before the entry must not count as after it.
    exchange_time = NOW + timedelta(minutes=10)
    ahead = FakeExchange(clock=lambda: exchange_time, prices={SYMBOL: PRICE})

    await replace(build(), market=ahead).place_entry(ENTRY)

    async with engine.connect() as conn:
        opened_at = await conn.scalar(select(paper_positions.c.opened_at))
    assert opened_at == exchange_time


async def test_prices_of_several_positions_are_asked_at_the_same_time(build: Build) -> None:
    await build().place_entry(ENTRY)
    await build().place_entry(ETH_ENTRY)

    async with asyncio.timeout(1):
        held = await replace(build(), market=MeetingMarket(build().market)).positions()

    assert len(held) == 2


async def test_a_price_blip_before_an_order_is_read_again(
    engine: AsyncEngine, build: Build, market: FakeExchange
) -> None:
    exchange = replace(build(), read_pause_seconds=0, market=FlakyMarket(market, failures=2))

    assert (await exchange.place_entry(ENTRY)).status == "filled"

    exchange = replace(exchange, market=FlakyMarket(market, failures=2))
    assert (await exchange.close_position(SYMBOL, "hubclose1")).status == "filled"
    assert await count(engine, paper_orders) == 2


async def test_a_dead_database_is_unavailable(
    migrated_database: DatabaseSettings, market: FakeExchange
) -> None:
    engine = create_database_engine(migrated_database.model_copy(update={"port": 1}))
    exchange = PaperExchange(
        market=market,
        store=SqlPaperStore(engine, starting_equity=EQUITY),
        limits=limits(),
        clock=lambda: NOW,
    )

    with pytest.raises(ExchangeRejected) as refused:
        await exchange.place_entry(ENTRY)
    assert refused.value.code == UNAVAILABLE_CODE  # nothing was written: not an unknown outcome
    with pytest.raises(ExchangeUnavailable):
        await exchange.positions()
    with pytest.raises(ExchangeUnavailable):
        await exchange.find_order(SYMBOL, ENTRY.client_order_id)
    await engine.dispose()


async def test_a_lost_commit_answer_is_an_unknown_outcome(
    engine: AsyncEngine, build: Build
) -> None:
    exchange = build()
    await exchange.equity()  # creates the account row

    def lose_the_answer(_: object) -> None:
        raise OperationalError("COMMIT", {}, ConnectionResetError("gone"))

    event.listen(engine.sync_engine, "commit", lose_the_answer)
    try:
        with pytest.raises(OrderOutcomeUnknown):
            await exchange.place_entry(ENTRY)
    finally:
        event.remove(engine.sync_engine, "commit", lose_the_answer)
