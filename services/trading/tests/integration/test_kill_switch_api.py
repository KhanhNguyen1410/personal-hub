"""Review focus 4 (API side): halted is written first, so a dead Temporal still blocks trading."""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from builders import stored_signal
from fake_starter import FakeKillSwitchStarter
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncEngine
from trading_api import DEFAULT_SCOPES, ISSUER, JWKS_URL, TradingApi

from hub_common.auth import AuthSettings
from hub_common.db import DatabaseSettings
from hub_common.testing.tokens import TokenFactory
from trading.adapters.db.risk_state import SqlRiskStateStore
from trading.adapters.db.snapshots import SqlSnapshotStore
from trading.adapters.db.trades import SqlTradeJournal
from trading.bootstrap import create_app
from trading.domain.journal import AccountSnapshot, TradeStatus
from trading.domain.market import Position, Side
from trading.settings import TradingSettings

pytestmark = pytest.mark.integration

NOW = datetime(2026, 3, 2, 3, 0, tzinfo=UTC)
AFTER = NOW + timedelta(minutes=1)


async def test_kill_switch_halts_and_starts_the_workflow(
    api: TradingApi, risk_state: SqlRiskStateStore, starter: FakeKillSwitchStarter
) -> None:
    response = await api.client.post("/v1/kill-switch", headers=api.auth())

    body = response.json()
    assert response.status_code == 202
    assert body["halted"] is True
    assert body["workflow_id"] == f"trading.kill-switch.{body['halt_id']}"
    assert [str(h) for h in starter.started] == [body["halt_id"]]
    assert await risk_state.is_halted()


async def test_kill_switch_sets_halted_even_when_temporal_is_down(
    api: TradingApi, risk_state: SqlRiskStateStore, starter: FakeKillSwitchStarter
) -> None:
    starter.fail = True

    response = await api.client.post("/v1/kill-switch", headers=api.auth())

    assert response.status_code == 503
    assert response.json()["type"] == "urn:hub:problem:kill-switch-not-started"
    assert await risk_state.is_halted()


async def test_kill_switch_twice_reuses_halt_id_and_workflow(
    api: TradingApi, starter: FakeKillSwitchStarter
) -> None:
    starter.fail = True
    await api.client.post("/v1/kill-switch", headers=api.auth())
    starter.fail = False

    retry = await api.client.post("/v1/kill-switch", headers=api.auth())
    again = await api.client.post("/v1/kill-switch", headers=api.auth())

    assert retry.status_code == again.status_code == 202
    assert retry.json() == again.json()
    assert len(starter.started) == 1


async def test_kill_switch_records_the_channel_from_the_token(
    api: TradingApi, risk_state: SqlRiskStateStore
) -> None:
    token = api.tokens.issue(scopes=("trading:kill",), subject="client:telegram-bot")

    await api.client.post("/v1/kill-switch", headers={"Authorization": f"Bearer {token}"})

    assert (await risk_state.halt_state()).halted_by == "telegram"


async def test_kill_switch_requires_trading_kill(api: TradingApi) -> None:
    response = await api.client.post("/v1/kill-switch", headers=api.auth("trading:execute"))

    assert response.status_code == 403


async def test_release_refused_while_positions_open(
    api: TradingApi, snapshots: SqlSnapshotStore, risk_state: SqlRiskStateStore
) -> None:
    await risk_state.halt(by="hub", now=NOW)
    position = Position(
        symbol="BTC-USDT-SWAP",
        side=Side.BUY,
        size=Decimal(1),
        entry_price=Decimal(100),
        mark_price=Decimal(100),
        stop_loss=Decimal(98),
        take_profit=None,
        unrealized_pnl=Decimal(0),
    )
    await snapshots.save(
        AccountSnapshot(
            taken_at=AFTER, equity=Decimal(1), available=Decimal(1), positions=(position,)
        )
    )

    response = await api.client.post("/v1/kill-switch/release", headers=api.auth())

    assert response.status_code == 409
    assert response.json()["type"] == "urn:hub:problem:positions-still-open"
    assert await risk_state.is_halted()


async def test_release_clears_halt(
    api: TradingApi, risk_state: SqlRiskStateStore, snapshots: SqlSnapshotStore
) -> None:
    await risk_state.halt(by="hub", now=NOW)
    await snapshots.save(
        AccountSnapshot(taken_at=AFTER, equity=Decimal(1), available=Decimal(1), positions=())
    )

    response = await api.client.post("/v1/kill-switch/release", headers=api.auth())

    assert (response.status_code, response.json()) == (200, {"halted": False})
    assert not await risk_state.is_halted()


async def test_release_when_not_halted_is_409(api: TradingApi) -> None:
    response = await api.client.post("/v1/kill-switch/release", headers=api.auth())

    assert response.status_code == 409
    assert response.json()["type"] == "urn:hub:problem:not-halted"


async def test_release_requires_trading_execute(api: TradingApi) -> None:
    response = await api.client.post("/v1/kill-switch/release", headers=api.auth("trading:kill"))

    assert response.status_code == 403


async def test_release_without_a_post_halt_snapshot_is_409_with_its_own_reason(
    api: TradingApi, risk_state: SqlRiskStateStore
) -> None:
    await risk_state.halt(by="hub", now=NOW)

    response = await api.client.post("/v1/kill-switch/release", headers=api.auth())

    assert response.status_code == 409
    assert response.json()["type"] == "urn:hub:problem:no-snapshot-after-halt"
    assert "no_snapshot_after_halt" in response.json()["detail"]
    assert await risk_state.is_halted()


async def test_release_with_a_live_order_is_409_trades_still_live(
    api: TradingApi,
    risk_state: SqlRiskStateStore,
    snapshots: SqlSnapshotStore,
    journal: SqlTradeJournal,
) -> None:
    trade_id = await journal.open_signal(stored_signal(), now=NOW)
    assert isinstance(trade_id, uuid.UUID)
    await journal.transition(trade_id, TradeStatus.PLACING, event="order", detail={}, now=NOW)
    await risk_state.halt(by="hub", now=NOW)
    await snapshots.save(
        AccountSnapshot(taken_at=AFTER, equity=Decimal(1), available=Decimal(1), positions=())
    )

    response = await api.client.post("/v1/kill-switch/release", headers=api.auth())

    assert response.status_code == 409
    assert response.json()["type"] == "urn:hub:problem:trades-still-live"
    assert "trades_still_live" in response.json()["detail"]


async def test_api_without_an_injected_starter_halts_and_answers_503_while_temporal_is_down(
    engine: AsyncEngine,
    migrated_database: DatabaseSettings,
    risk_state: SqlRiskStateStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The real wiring: the API must boot and halt with no Temporal reachable (it connects lazily),
    # and a connect that goes nowhere must be bounded.
    monkeypatch.setenv("HUB_TEMPORAL_ADDRESS", "127.0.0.1:1")
    monkeypatch.setenv("HUB_TEMPORAL_CONNECT_TIMEOUT_SECONDS", "1")
    tokens = TokenFactory(ISSUER)
    app = create_app(
        TradingSettings(),
        migrated_database,
        AuthSettings(jwks_url=JWKS_URL, issuer=ISSUER),
        tokens.key_source(),
    )
    headers = {"Authorization": f"Bearer {tokens.issue(scopes=DEFAULT_SCOPES)}"}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post("/v1/kill-switch", headers=headers)

    assert response.status_code == 503
    assert response.json()["type"] == "urn:hub:problem:kill-switch-not-started"
    assert await risk_state.is_halted()
    assert engine is not None
    await app.state.engine.dispose()
