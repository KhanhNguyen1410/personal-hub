"""A Bybit testnet on `respx`, with just enough state for a trade round trip.

Market data (tickers, klines, instruments) replays the fixtures recorded from the testnet. The
private answers below are NOT recordings: they are hand-made from the v5 docs, because the testnet
refused the key (10003) when Task 8b ran. Replace them with fixtures once `record-fixtures` works.
"""

import json
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any, Final

import httpx
import respx
from bybit_fixtures import load_fixture
from bybit_stub import BASE, answer, listing, order_row, position_row

from trading.domain.market import EntryOrder, Side

SYMBOL: Final = "BTCUSDT"
ENTRY: Final = EntryOrder(
    symbol=SYMBOL,
    side=Side.BUY,
    qty=Decimal("0.01"),
    stop_loss=Decimal(96500),
    take_profit=Decimal(99400),
    client_order_id="hubtest0001",
)


def forming_candle_at() -> datetime:
    """Open time of the newest recorded candle, which was still forming when recorded."""
    newest = load_fixture(f"kline_{SYMBOL}")["result"]["list"][0]
    return datetime.fromtimestamp(int(newest[0]) / 1000, tz=UTC)


def replay_clock() -> datetime:
    return forming_candle_at() + timedelta(minutes=1)


@dataclass(slots=True)
class BybitReplay:
    position_open: bool = False
    stops_set: bool = False
    resting: bool = False  # someone's limit order in the book
    orders: dict[str, str] = field(default_factory=dict)  # orderLinkId -> qty filled
    reject_next_with: int | None = None
    echo: str = ""  # makes the balance answer echo a value, to test the recorder's leak check

    def create(self, request: httpx.Request) -> httpx.Response:
        if self.reject_next_with is not None:
            code, self.reject_next_with = self.reject_next_with, None
            return answer(code=code, msg="refused")
        body = json.loads(request.content)
        if body.get("reduceOnly") and not self.position_open:
            return answer(code=110017, msg="current position is zero")
        if Decimal(body["qty"]) != 0 and Decimal(body["qty"]) < Decimal("0.001"):
            return answer(code=10001, msg="qty invalid")
        link = body.get("orderLinkId", "")
        self.orders[link] = body["qty"]
        self.position_open = not body.get("reduceOnly", False)
        self.stops_set = self.position_open
        return answer({"orderId": f"ex-{link}", "orderLinkId": link})

    def realtime(self, request: httpx.Request) -> httpx.Response:
        link = request.url.params.get("orderLinkId")
        if link is None:  # listing of open orders: the two conditional orders of a Full TP/SL
            open_stops = self.position_open and self.stops_set
            stops = [
                order_row("", "Untriggered", stopOrderType=kind)
                for kind in ("StopLoss", "TakeProfit")
            ]
            resting = [order_row("byhand", "New")] if self.resting else []
            return listing(*resting, *(stops if open_stops else []))
        return listing(*([order_row(link)] if link in self.orders else []))

    def history(self, request: httpx.Request) -> httpx.Response:
        link = request.url.params["orderLinkId"]
        return listing(*([order_row(link)] if link in self.orders else []))

    def positions(self, _: httpx.Request) -> httpx.Response:
        if not self.position_open:
            flat = position_row(side="", size="0", stopLoss="", takeProfit="")
            return listing(flat)
        stops = {} if self.stops_set else {"stopLoss": "", "takeProfit": ""}
        return listing(position_row(**stops))

    def cancel_all(self, request: httpx.Request) -> httpx.Response:
        # v5 docs: without `orderFilter` every kind goes, TP/SL included; `StopOrder` spares TP/SL
        # only together with `stopOrderType=Stop`.
        body = json.loads(request.content)
        order_filter = body.get("orderFilter")
        takes_stops = order_filter is None or (
            order_filter == "StopOrder" and body.get("stopOrderType") != "Stop"
        )
        cancelled: list[dict[str, str]] = []
        if takes_stops and self.stops_set:
            cancelled = [{"orderId": "sl"}, {"orderId": "tp"}]
            self.stops_set = False
        return answer({"list": cancelled, "success": "1"})

    def wallet(self, _: httpx.Request) -> httpx.Response:
        account: dict[str, Any] = {
            "totalAvailableBalance": "9675.1",
            "coin": [{"coin": "USDT", "equity": "10001.3"}],
        }
        if self.echo:
            account["memo"] = self.echo
        return listing(account)


def _recorded(prefix: str) -> Any:
    def reply(request: httpx.Request) -> httpx.Response:
        body = load_fixture(f"{prefix}_{request.url.params['symbol']}")
        return httpx.Response(200, json=body)

    return reply


def replay_router(router: respx.MockRouter) -> BybitReplay:
    """Mount every endpoint the adapter uses on `router`; returns the state to steer it."""
    replay = BybitReplay()
    closed = {
        "orderId": "ex-close",
        "closedSize": "0.01",
        "avgEntryPrice": "97450.5",
        "avgExitPrice": "98100.2",
        "closedPnl": "6.3889",
        "updatedTime": str(int(datetime.now(UTC).timestamp() * 1000)),
    }
    get = {
        "market/tickers": _recorded("tickers"),
        "market/kline": _recorded("kline"),
        "market/instruments-info": _recorded("instruments"),
        "account/wallet-balance": replay.wallet,
        "position/list": replay.positions,
        "position/closed-pnl": lambda _: listing(closed),
        "order/realtime": replay.realtime,
        "order/history": replay.history,
    }
    post = {
        "position/set-leverage": lambda _: answer(),
        "order/create": replay.create,
        "order/cancel-all": replay.cancel_all,
    }
    for path, reply in get.items():
        router.get(f"{BASE}/v5/{path}").mock(side_effect=reply)
    for path, reply in post.items():
        router.post(f"{BASE}/v5/{path}").mock(side_effect=reply)
    return replay
