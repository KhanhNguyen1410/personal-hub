"""P4b acceptance: signal, approval, paper position, stop or target, booked PnL.

Run by `make paper-smoke` on the stack of `make obs-up` (Compose project `personal-hub-obs`), where
prices are whatever the test sets on `bybit_server.py`. The real worker, workflows and database do
the rest. Never on the dev stack: `require_smoke_project` refuses it.
"""

import asyncio
import time
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Final

import httpx
import pytest
from hub_stack import TRADING, Hub, until
from obs_smoke import ObsStack, OpenedTrade

pytestmark = pytest.mark.smoke

TAKER_FEE: Final = Decimal("0.00055")
SLIPPAGE: Final = Decimal("0.0002")
SECONDS_PER_MINUTE: Final = 60
SETTLED_SECONDS: Final = 240  # the minute has to close, then the sync of the next one
KILLED_SECONDS: Final = 120
REJECTED_SECONDS: Final = 30
SERVING_WITHIN_SECONDS: Final = 5.0
PAST_THE_LEVEL: Final = Decimal(1)
EXPECTED_EVENTS: Final = {
    "signal",
    "risk",
    "approval",
    "recheck",
    "order",
    "stop_loss_verified",
    "closed",
}


@dataclass(frozen=True, slots=True, kw_only=True)
class Bet:
    """One position to open, and the level its price is then pushed through."""

    symbol: str
    side: str
    level: str  # "stop_loss" or "take_profit"

    @property
    def direction(self) -> int:
        return 1 if self.side == "buy" else -1


def entry_of(bet: Bet, price: Decimal) -> Decimal:
    return price * (1 + bet.direction * SLIPPAGE)


def pnl_of(bet: Bet, trade: dict[str, Any], entry: Decimal, exit_: Decimal) -> Decimal:
    """Worked out here from the rules of ADR-019, not with the code under test."""
    qty = Decimal(trade["qty"])
    return bet.direction * (exit_ - entry) * qty - (entry + exit_) * qty * TAKER_FEE


async def next_minute() -> None:
    """Wait for a new minute: the one a position was opened in is never looked at."""
    await asyncio.sleep(SECONDS_PER_MINUTE - time.time() % SECONDS_PER_MINUTE + 1)


async def push_through(stack: ObsStack, bet: Bet, trade: dict[str, Any]) -> None:
    level = Decimal(trade[bet.level])
    outwards = bet.direction if bet.level == "take_profit" else -bet.direction
    await stack.set_price(bet.symbol, level + outwards * PAST_THE_LEVEL)


async def positions(hub: Hub) -> list[dict[str, Any]]:
    account = await hub.get(f"{TRADING}/account")
    found: list[dict[str, Any]] = account["positions"]
    return found


@pytest.mark.parametrize(
    "bets",
    [
        (
            Bet(symbol="BTCUSDT", side="buy", level="stop_loss"),
            Bet(symbol="ETHUSDT", side="sell", level="take_profit"),
        ),
        (
            Bet(symbol="BTCUSDT", side="sell", level="stop_loss"),
            Bet(symbol="ETHUSDT", side="buy", level="take_profit"),
        ),
    ],
    ids=["long-stop-and-short-target", "short-stop-and-long-target"],
)
async def test_a_touched_level_closes_the_trade_with_the_exact_pnl(
    stack: ObsStack, gateway: httpx.AsyncClient, bets: tuple[Bet, ...]
) -> None:
    hub = await Hub.login(gateway)
    before = {bet: await stack.last_price(bet.symbol) for bet in bets}
    opened: dict[Bet, OpenedTrade] = {
        bet: await stack.open_position(hub, bet.symbol, bet.side) for bet in bets
    }

    async def both_shown() -> bool | None:
        shown = {(p["symbol"], p["side"]) for p in await positions(hub)}
        return True if shown == {(bet.symbol, bet.side) for bet in bets} else None

    await until(both_shown, within=SETTLED_SECONDS, what="both positions on the account page")
    await next_minute()
    for bet, position in opened.items():
        await push_through(stack, bet, position.trade)

    for bet, position in opened.items():
        closed = await hub.trade(position.workflow_id, "closed", within=SETTLED_SECONDS)
        entry, exit_ = entry_of(bet, before[bet]), Decimal(closed[bet.level])
        assert Decimal(closed["entry_price"]) == entry
        assert Decimal(closed["realized_pnl"]) == pnl_of(bet, closed, entry, exit_)
        assert {event["kind"] for event in closed["events"]} >= EXPECTED_EVENTS

    async def flat() -> bool | None:
        return True if await positions(hub) == [] else None

    await until(flat, within=SETTLED_SECONDS, what="no position left")
    await stack.assert_only_public_prices_were_asked()


async def test_the_kill_switch_closes_the_position_and_blocks_new_trades(
    stack: ObsStack, gateway: httpx.AsyncClient
) -> None:
    hub = await Hub.login(gateway)
    bet = Bet(symbol="BTCUSDT", side="buy", level="stop_loss")
    price = await stack.last_price(bet.symbol)
    opened = await stack.open_position(hub, bet.symbol, bet.side)

    await hub.kill()

    closed = await hub.trade(opened.workflow_id, "closed", within=KILLED_SECONDS)
    entry, exit_ = entry_of(bet, price), price * (1 - SLIPPAGE)
    assert Decimal(closed["realized_pnl"]) == pnl_of(bet, closed, entry, exit_)

    blocked = await stack.worker_cli("force-signal", "--symbol", bet.symbol, "--side", bet.side)
    rejected = await hub.trade(blocked, "rejected_by_risk", within=REJECTED_SECONDS)
    assert rejected["reject_reason"] == "halted"

    await hub.release()
    assert await positions(hub) == []


async def test_the_api_keeps_serving_when_worker_and_temporal_are_down(
    stack: ObsStack, gateway: httpx.AsyncClient
) -> None:
    hub = await Hub.login(gateway)
    await stack.docker("stop", "trading-worker", "temporal")
    try:
        started = time.monotonic()
        account = await hub.get(f"{TRADING}/account")
        trades = await hub.get(f"{TRADING}/trades")
        elapsed = time.monotonic() - started
        candles = await hub.get(f"{TRADING}/candles", symbol="BTCUSDT", interval="1")
    finally:
        await stack.docker("up", "-d", "--no-deps", "--wait", "temporal")
        await stack.docker("up", "-d", "--no-deps", "trading-worker")

    assert account["environment"] == "paper"
    assert "items" in trades
    assert candles["candles"]
    assert elapsed < SERVING_WITHIN_SECONDS
