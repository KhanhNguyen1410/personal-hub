"""`GET /v1/trades` and `GET /v1/trades/{id}`."""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from builders import stored_signal
from trading_api import TradingApi

from trading.adapters.db.trades import SqlTradeJournal
from trading.domain.journal import TradeFields, TradeStatus

pytestmark = pytest.mark.integration

NOW = datetime(2026, 3, 2, 3, 0, tzinfo=UTC)


async def seed(journal: SqlTradeJournal, count: int) -> list[uuid.UUID]:
    ids = []
    for index in range(count):
        result = await journal.open_signal(
            stored_signal(symbol=f"S{index}-USDT-SWAP"), now=NOW + timedelta(minutes=index)
        )
        assert isinstance(result, uuid.UUID)
        ids.append(result)
    return ids


async def test_trades_api_lists_newest_first_with_cursor(
    api: TradingApi, journal: SqlTradeJournal
) -> None:
    ids = await seed(journal, 3)

    first = (await api.client.get("/v1/trades?limit=2", headers=api.auth())).json()
    second = (
        await api.client.get(
            f"/v1/trades?limit=2&cursor={first['next_cursor']}", headers=api.auth()
        )
    ).json()

    assert [t["id"] for t in first["items"]] == [str(ids[2]), str(ids[1])]
    assert [t["id"] for t in second["items"]] == [str(ids[0])]
    assert second["next_cursor"] is None


async def test_trades_api_requires_trading_read(api: TradingApi) -> None:
    response = await api.client.get("/v1/trades", headers=api.auth("trading:execute"))

    assert response.status_code == 403


async def test_trades_api_without_token_is_401(api: TradingApi) -> None:
    assert (await api.client.get("/v1/trades")).status_code == 401


async def test_trades_api_rejects_a_bad_cursor(api: TradingApi) -> None:
    response = await api.client.get("/v1/trades?cursor=not-a-cursor", headers=api.auth())

    assert response.status_code == 400
    assert response.json()["type"] == "urn:hub:problem:invalid-cursor"


async def test_trades_api_filters_by_status(api: TradingApi, journal: SqlTradeJournal) -> None:
    ids = await seed(journal, 2)
    await journal.transition(ids[0], TradeStatus.DECLINED, event="approval", detail={}, now=NOW)

    body = (await api.client.get("/v1/trades?status=declined", headers=api.auth())).json()

    assert [t["id"] for t in body["items"]] == [str(ids[0])]


async def test_trades_api_shows_money_as_strings_and_missing_as_null(
    api: TradingApi, journal: SqlTradeJournal
) -> None:
    (trade_id,) = await seed(journal, 1)
    await journal.transition(
        trade_id,
        TradeStatus.PLACING,
        event="order",
        detail={},
        now=NOW,
        fields=TradeFields(qty=Decimal("0.123"), leverage=3),
    )

    trade: dict[str, Any] = (
        await api.client.get(f"/v1/trades/{trade_id}", headers=api.auth())
    ).json()

    assert (trade["entry_price"], trade["stop_loss"], trade["qty"]) == ("100", "98", "0.123")
    assert trade["leverage"] == 3
    assert trade["exchange_order_id"] is None
    assert trade["status"] == "placing"
    assert trade["side"] == "buy"
    assert [e["kind"] for e in trade["events"]] == ["signal", "order"]


async def test_trade_detail_of_unknown_id_is_404(api: TradingApi) -> None:
    response = await api.client.get(f"/v1/trades/{uuid.uuid4()}", headers=api.auth())

    assert response.status_code == 404
    assert response.json()["type"] == "urn:hub:problem:trade-not-found"
