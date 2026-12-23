"""P4 acceptance on the running stack against the real Bybit testnet: `make trading-smoke`.

Needs `make up profile="web learning engine trading trading-worker"` (plus `telegram` for
`make trading-smoke via=telegram`), `make seed-dev-user seed-service-clients` and a valid testnet
key in `var/secrets/`. Never in CI and never in `make smoke`.

WATCH: these tests place real (testnet) orders, engage the kill switch and release it, and stop
containers. A test that fails half-way leaves the stack as it is, to be looked at: check
`make trading-inspect` and the account page.
"""

import asyncio
import os
import ssl
import time
from collections.abc import AsyncIterator

import httpx
import pytest
from testnet_stack import (
    APPROVALS,
    CERT,
    HUB_ORIGIN,
    REQUEST_TIMEOUT_SECONDS,
    TRADING,
    Compose,
    Hub,
    require_not_halted,
    until,
)

pytestmark = pytest.mark.smoke

SYMBOL = "BTCUSDT"
TELEGRAM_WAIT_SECONDS = 300  # someone has to take out their phone
HUB_WAIT_SECONDS = 30
OPEN_WAIT_SECONDS = 60
FLAT_WAIT_SECONDS = 60
CLOSED_WAIT_SECONDS = 180  # two sync runs and some slack
SERVING_WITHIN_SECONDS = 5.0
EXPECTED_EVENTS = {
    "signal",
    "risk",
    "approval",
    "recheck",
    "order",
    "stop_loss_verified",
    "closed",
}


@pytest.fixture
def via() -> str:
    channel = os.environ.get("TRADING_SMOKE_VIA", "hub")
    assert channel in {"hub", "telegram"}, f"via must be hub or telegram, not {channel}"
    return channel


@pytest.fixture
def compose() -> Compose:
    return Compose()


@pytest.fixture
async def gateway() -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(
        base_url=HUB_ORIGIN,
        verify=ssl.create_default_context(cafile=CERT),
        timeout=REQUEST_TIMEOUT_SECONDS,
    ) as client:
        yield client


@pytest.fixture
async def hub(gateway: httpx.AsyncClient, compose: Compose) -> Hub:
    """A logged-in user on a working stack whose kill switch is off (never forced off)."""
    await asyncio.to_thread(compose.require_worker)
    hub = await Hub.login(gateway)
    await require_not_halted(hub)
    return hub


async def inspect_positions(compose: Compose) -> list[dict[str, str | None]]:
    account = await asyncio.to_thread(compose.inspect)
    positions: list[dict[str, str | None]] = account["positions"]
    return [p for p in positions if p["symbol"] == SYMBOL]


async def test_signal_to_journal_round_trip_on_bybit_testnet(
    hub: Hub, compose: Compose, via: str
) -> None:
    workflow_id = await asyncio.to_thread(compose.force_signal, SYMBOL, "buy")
    approval = await hub.approval(workflow_id)
    if via == "hub":
        response = await hub.post(f"{APPROVALS}/{approval['id']}/decision", {"decision": "approve"})
        assert response.status_code == 200, response.text
    wait = TELEGRAM_WAIT_SECONDS if via == "telegram" else HUB_WAIT_SECONDS
    decided = await hub.decided(approval["id"], within=wait)
    assert (decided["status"], decided["decided_via"]) == ("approved", via)

    opened = await hub.trade(workflow_id, "open", within=OPEN_WAIT_SECONDS)
    (position,) = await inspect_positions(compose)
    assert position["stop_loss"] is not None
    assert opened["stop_loss"] is not None

    await hub.kill()

    async def flat() -> bool | None:
        return True if await inspect_positions(compose) == [] else None

    await until(flat, within=FLAT_WAIT_SECONDS, what=f"closing the {SYMBOL} position")
    closed = await hub.trade(workflow_id, "closed", within=CLOSED_WAIT_SECONDS)

    assert closed["realized_pnl"] is not None
    assert {event["kind"] for event in closed["events"]} >= EXPECTED_EVENTS
    await hub.release()


async def test_new_signal_is_blocked_while_halted(hub: Hub, compose: Compose) -> None:
    await hub.kill()
    workflow_id = await asyncio.to_thread(compose.force_signal, SYMBOL, "buy")

    rejected = await hub.trade(workflow_id, "rejected_by_risk", within=HUB_WAIT_SECONDS)

    assert rejected["reject_reason"] == "halted"
    assert await inspect_positions(compose) == []
    await hub.release()


async def test_trading_api_keeps_serving_when_worker_and_temporal_are_down(
    gateway: httpx.AsyncClient, compose: Compose
) -> None:
    hub = await Hub.login(gateway)

    with compose.stopped("trading-worker"), compose.stopped("temporal"):
        started = time.monotonic()
        account = await hub.get(f"{TRADING}/account")
        trades = await hub.get(f"{TRADING}/trades")
        elapsed = time.monotonic() - started

    assert account["environment"] == "testnet"
    assert "items" in trades
    assert elapsed < SERVING_WITHIN_SECONDS
