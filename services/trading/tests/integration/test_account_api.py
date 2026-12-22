"""`GET /v1/account`."""

from datetime import UTC, datetime
from decimal import Decimal

import pytest
from trading_api import TradingApi

from hub_common.temporal.time import business_date
from trading.adapters.db.risk_state import SqlRiskStateStore
from trading.adapters.db.snapshots import SqlSnapshotStore
from trading.domain.journal import AccountSnapshot
from trading.domain.market import Position, Side

pytestmark = pytest.mark.integration

NOW = datetime.now(UTC)


async def test_account_api_without_snapshot_returns_empty_positions(api: TradingApi) -> None:
    body = (await api.client.get("/v1/account", headers=api.auth())).json()

    assert body["environment"] == "demo"
    assert body["snapshot_at"] is None
    assert body["positions"] == []
    assert body["equity"] is None
    assert body["risk"]["halted"] is False
    assert body["risk"]["trades_today"] == 0
    assert body["risk"]["limits"]["max_trades_per_day"] == "5"


async def test_account_api_requires_trading_read(api: TradingApi) -> None:
    response = await api.client.get("/v1/account", headers=api.auth("trading:kill"))

    assert response.status_code == 403


async def test_account_api_shows_snapshot_and_day_loss(
    api: TradingApi, snapshots: SqlSnapshotStore, risk_state: SqlRiskStateStore
) -> None:
    day = business_date(NOW)
    await risk_state.context(equity=Decimal(10000), day=day, open_symbols=frozenset())
    position = Position(
        symbol="BTC-USDT-SWAP",
        side=Side.BUY,
        size=Decimal("0.5"),
        entry_price=Decimal(100),
        mark_price=Decimal(101),
        stop_loss=Decimal(98),
        take_profit=None,
        unrealized_pnl=Decimal("0.5"),
    )
    await snapshots.save(
        AccountSnapshot(
            taken_at=NOW, equity=Decimal(9700), available=Decimal(9000), positions=(position,)
        )
    )

    body = (await api.client.get("/v1/account", headers=api.auth())).json()

    assert (body["equity"], body["available"]) == ("9700", "9000")
    assert body["positions"] == [
        {
            "symbol": "BTC-USDT-SWAP",
            "side": "buy",
            "size": "0.5",
            "entry_price": "100",
            "mark_price": "101",
            "stop_loss": "98",
            "take_profit": None,
            "unrealized_pnl": "0.5",
        }
    ]
    assert body["risk"]["day_start_equity"] == "10000"
    assert Decimal(body["risk"]["day_loss_pct"]) == Decimal("0.03")
