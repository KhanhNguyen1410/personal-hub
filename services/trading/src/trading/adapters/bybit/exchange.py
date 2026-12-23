"""`BybitExchange`: the three exchange ports over Bybit v5 REST, USDT linear contracts.

Linear contracts are sized in coin, so no unit conversion happens here. The account must be in
one-way position mode (`positionIdx=0`).
"""

import asyncio
from collections.abc import Callable, Iterable
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any, Final

from trading.adapters.bybit.client import BybitClient
from trading.adapters.bybit.errors import (
    DUPLICATE_LINK_ID,
    LEVERAGE_UNCHANGED,
    REDUCE_ONLY_NO_POSITION,
)
from trading.adapters.bybit.parsing import (
    CANDLE_INTERVAL,
    CATEGORY,
    INTERVAL,
    candle_from_row,
    from_ms,
    is_closed,
    parse_instrument,
    to_ms,
)
from trading.domain.errors import (
    NO_POSITION_CODE,
    ExchangeError,
    ExchangeRejected,
    ExchangeUnavailable,
    OrderOutcomeUnknown,
    PositionModeUnsupported,
)
from trading.domain.market import (
    AccountBalance,
    Candle,
    ClosedPnl,
    EntryOrder,
    InstrumentRules,
    OrderStatus,
    PlacedOrder,
    Position,
    Side,
    ensure_client_order_id,
)

SETTLE_COIN: Final = "USDT"
ACCOUNT_TYPE: Final = "UNIFIED"
ONE_WAY: Final = 0
POSITION_PAGE: Final = "200"
ORDER_PAGE: Final = "50"
PNL_PAGE: Final = "100"
# closed-pnl accepts at most a seven-day window per query.
PNL_WINDOW: Final = timedelta(days=7)
MAX_CANCEL_PASSES: Final = 5
# WATCH: `cancel-all` không có `orderFilter` huỷ CẢ SL/TP của vị thế (tài liệu v5). Hai lời gọi này
# chỉ huỷ lệnh thường, và lệnh điều kiện trừ TP/SL và trailing stop (`stopOrderType=Stop`).
CANCEL_FILTERS: Final = (
    {"orderFilter": "Order"},
    {"orderFilter": "StopOrder", "stopOrderType": "Stop"},
)
# `stopOrderType` of orders that only ever reduce the position they belong to.
POSITION_STOPS: Final = frozenset(
    {
        "StopLoss",
        "TakeProfit",
        "PartialStopLoss",
        "PartialTakeProfit",
        "TrailingStop",
        "MmRateClose",
    }
)
# Reads of the position before a close is sent (final review S2); pause between them, seconds.
CLOSE_READ_ATTEMPTS: Final = 3
CLOSE_READ_PAUSE_SECONDS: Final = 0.5
# By default the order history leaves these out; a dead order has to be asked for.
DEAD_STATUSES: Final = "Cancelled,Rejected,Deactivated"
STATUS: Final[dict[str, OrderStatus]] = {
    "Created": "new",
    "New": "new",
    "Active": "new",
    "Untriggered": "new",
    "Triggered": "new",
    "PartiallyFilled": "partially_filled",
    "Filled": "filled",
    "Cancelled": "cancelled",
    "PartiallyFilledCanceled": "cancelled",
    "Deactivated": "cancelled",
    "Rejected": "rejected",
}
_SIDES: Final = {"Buy": Side.BUY, "Sell": Side.SELL}
_WIRE_SIDE: Final = {Side.BUY: "Buy", Side.SELL: "Sell"}
_OPPOSITE: Final = {Side.BUY: Side.SELL, Side.SELL: Side.BUY}


def _plain(value: Decimal) -> str:
    """`96500` not `9.65E+4`: Bybit rejects exponent notation."""
    return format(value.normalize(), "f")


def _price_or_none(text: str) -> Decimal | None:
    """Bybit writes "no stop-loss" as an empty string or as zero."""
    value = Decimal(text or 0)
    return value or None


class BybitExchange:
    def __init__(
        self,
        client: BybitClient,
        *,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        read_pause_seconds: float = CLOSE_READ_PAUSE_SECONDS,
    ) -> None:
        self._client = client
        self._now = now
        self._read_pause = read_pause_seconds
        self._instruments: dict[str, InstrumentRules] = {}

    async def _rows(self, path: str, params: dict[str, str], *, private: bool = False) -> list[Any]:
        query = {"category": CATEGORY, **params}
        result = await self._client.get(path, query, private=private)
        rows: list[Any] = result.get("list") or []
        return rows

    # --- startup check ---------------------------------------------------------------------
    async def ensure_one_way_mode(self, symbols: Iterable[str]) -> None:
        for symbol in symbols:
            rows = await self._rows("/v5/position/list", {"symbol": symbol}, private=True)
            if any(int(row["positionIdx"]) != ONE_WAY for row in rows):
                msg = f"{symbol} is in hedge mode; set One-Way Mode on the Bybit testnet"
                raise PositionModeUnsupported(msg)

    # --- MarketDataReader ------------------------------------------------------------------
    async def closed_candles(self, symbol: str, *, limit: int) -> list[Candle]:
        # One row more than asked: the newest is usually the candle still forming.
        params = {"symbol": symbol, "interval": INTERVAL, "limit": str(limit + 1)}
        rows = await self._rows("/v5/market/kline", params)
        now = self._now()
        candles = (candle_from_row(symbol, row) for row in rows)
        closed = [c for c in candles if is_closed(c, CANDLE_INTERVAL, now)]
        # WATCH: Bybit trả mới nhất trước.
        return closed[::-1][-limit:]

    async def last_price(self, symbol: str) -> Decimal:
        [row] = await self._rows("/v5/market/tickers", {"symbol": symbol})
        return Decimal(row["lastPrice"])

    async def instrument(self, symbol: str) -> InstrumentRules:
        if symbol not in self._instruments:
            rows = await self._rows("/v5/market/instruments-info", {"symbol": symbol})
            if not rows:
                msg = f"no instrument {symbol}"
                raise ExchangeRejected(msg)
            self._instruments[symbol] = parse_instrument(symbol, rows[0])
        return self._instruments[symbol]

    # --- OrderPlacer -----------------------------------------------------------------------
    async def set_leverage(self, symbol: str, leverage: int) -> None:
        body = {
            "category": CATEGORY,
            "symbol": symbol,
            "buyLeverage": str(leverage),
            "sellLeverage": str(leverage),
        }
        try:
            await self._client.post("/v5/position/set-leverage", body)
        except ExchangeRejected as err:
            if err.code != str(LEVERAGE_UNCHANGED):
                raise

    async def place_entry(self, order: EntryOrder) -> PlacedOrder:
        ensure_client_order_id(order.client_order_id)
        body = {
            **_market_order(order.symbol, order.side, order.client_order_id),
            "qty": _plain(order.qty),
            "tpslMode": "Full",
            "stopLoss": _plain(order.stop_loss),
            "takeProfit": _plain(order.take_profit),
            "slTriggerBy": "MarkPrice",
            "tpTriggerBy": "MarkPrice",
        }
        order_id = await self._send_order(body)
        return await self._after_accept(order.symbol, order.client_order_id, order_id)

    async def close_position(self, symbol: str, client_order_id: str) -> PlacedOrder:
        ensure_client_order_id(client_order_id)
        # Nothing sent yet: a failure reading the position is a plain error, not "unknown".
        held = next((p for p in await self._positions_before_close() if p.symbol == symbol), None)
        if held is None:
            msg = f"no position on {symbol}"
            raise ExchangeRejected(msg, code=NO_POSITION_CODE)
        # WATCH: `reduceOnly` + `closeOnTrigger` + qty "0" = đóng HẾT vị thế đang có (tài liệu v5,
        # create-order, `qty`). reduceOnly bảo đảm lệnh này không bao giờ mở hay đảo vị thế, kể cả
        # khi vị thế vừa đổi sau lúc đọc.
        # WATCH: qty "0" chỉ đóng tối đa `maxMktOrderQty` của cặp trong một lệnh; vị thế lớn hơn
        # mức đó còn sót phần dư. Size của P4 nhỏ hơn rất xa; P8 (mainnet) phải kiểm lại.
        body = {
            **_market_order(symbol, _OPPOSITE[held.side], client_order_id),
            "qty": "0",
            "reduceOnly": True,
            "closeOnTrigger": True,
        }
        try:
            order_id = await self._send_order(body)
        except ExchangeRejected as err:
            if err.code != str(REDUCE_ONLY_NO_POSITION):
                raise
            raise ExchangeRejected(err.message, code=NO_POSITION_CODE) from err
        return await self._after_accept(symbol, client_order_id, order_id)

    async def _positions_before_close(self) -> list[Position]:
        """The positions, read up to `CLOSE_READ_ATTEMPTS` times; nothing has been sent yet."""
        # WATCH: close chạy dưới NO_RETRY; một lần đọc lỗi (chưa gửi gì) mà ném ra thì workflow
        # đi tra clOrdId của một lệnh KHÔNG tồn tại suốt 2 phút, vị thế thiếu SL bị bỏ cho người.
        # Chỉ thử lại ExchangeUnavailable (mạng, 5xx, bận); sai khoá thì ném ngay.
        for _ in range(CLOSE_READ_ATTEMPTS - 1):
            try:
                return await self.positions()
            except ExchangeUnavailable:
                await asyncio.sleep(self._read_pause)
        return await self.positions()

    async def _send_order(self, body: dict[str, Any]) -> str | None:
        try:
            result = await self._client.post("/v5/order/create", body)
        except ExchangeUnavailable as err:
            # WATCH: từ lúc request rời máy, mọi lỗi "thử lại được" đều thành "không rõ kết quả":
            # lệnh có thể đã vào sổ. Người gọi tra theo clOrdId, không gửi lại.
            msg = f"order outcome unknown ({err})"
            raise OrderOutcomeUnknown(msg, code=err.code) from err
        except ExchangeRejected as err:
            if err.code != str(DUPLICATE_LINK_ID):
                raise
            msg = f"order outcome unknown ({err.message})"
            raise OrderOutcomeUnknown(msg, code=err.code) from err
        order_id: str | None = result.get("orderId") or None
        return order_id

    async def _after_accept(
        self, symbol: str, client_order_id: str, exchange_order_id: str | None
    ) -> PlacedOrder:
        """Fill details of an order the exchange accepted; never fails the whole call."""
        # LEARN: `order/create` chỉ là "đã nhận" (bất đồng bộ); trạng thái khớp phải tra riêng.
        try:
            found = await self.find_order(symbol, client_order_id)
        except ExchangeError:
            found = None
        if found is not None:
            return found
        return PlacedOrder(
            client_order_id=client_order_id,
            exchange_order_id=exchange_order_id,
            status="new",
            filled_qty=Decimal(0),
            avg_price=None,
        )

    async def find_order(self, symbol: str, client_order_id: str) -> PlacedOrder | None:
        params = {"symbol": symbol, "orderLinkId": client_order_id}
        lookups = (
            ("/v5/order/realtime", params),
            ("/v5/order/history", params),
            ("/v5/order/history", {**params, "orderStatus": DEAD_STATUSES}),
        )
        for path, query in lookups:
            for row in await self._rows(path, query, private=True):
                if row.get("orderLinkId") == client_order_id:
                    return _placed(row)
        return None

    async def cancel_all(self) -> int:
        """Cancel every USDT linear order except a position's own TP/SL; raises unless all went."""
        scope = {"category": CATEGORY, "settleCoin": SETTLE_COIN}
        cancelled = 0
        for _ in range(MAX_CANCEL_PASSES):
            for order_filter in CANCEL_FILTERS:
                result = await self._client.post("/v5/order/cancel-all", {**scope, **order_filter})
                # WATCH: kill switch dựa vào hợp đồng "huỷ hết hoặc ném lỗi"; `success` khác "1",
                # hay còn lệnh mở sau mọi lượt, đều là lỗi để activity thử lại.
                if result.get("success") != "1":
                    msg = "cancel-all did not succeed"
                    raise ExchangeUnavailable(msg)
                cancelled += len(result.get("list") or [])
            if not await self.has_open_orders():
                return cancelled
        msg = f"orders are still open after {MAX_CANCEL_PASSES} cancel-all passes"
        raise ExchangeUnavailable(msg)

    async def has_open_orders(self) -> bool:
        """Whether any USDT linear order is open, other than a position's own TP/SL."""
        # WATCH: phải đọc hết các trang: SL/TP được giữ lại có thể lấp đầy trang đầu.
        query = {"category": CATEGORY, "settleCoin": SETTLE_COIN, "limit": ORDER_PAGE}
        cursor = ""
        while True:
            params = {**query, "cursor": cursor} if cursor else query
            result = await self._client.get("/v5/order/realtime", params, private=True)
            rows = result.get("list") or []
            if any(row.get("stopOrderType") not in POSITION_STOPS for row in rows):
                return True
            cursor = result.get("nextPageCursor") or ""
            if not cursor or not rows:
                return False

    # --- PositionReader --------------------------------------------------------------------
    async def positions(self) -> list[Position]:
        query = {"settleCoin": SETTLE_COIN, "limit": POSITION_PAGE}
        rows = await self._rows("/v5/position/list", query, private=True)
        return [_position(row) for row in rows if Decimal(row["size"] or 0) != 0]

    async def equity(self) -> AccountBalance:
        params = {"accountType": ACCOUNT_TYPE, "coin": SETTLE_COIN}
        result = await self._client.get("/v5/account/wallet-balance", params, private=True)
        [account] = result["list"]
        # WATCH: `totalEquity` là USD gồm mọi coin; vốn của chiến lược là equity của USDT. Phần
        # khả dụng Bybit chỉ cho ở mức tài khoản, nên chặn trên bằng equity USDT.
        for coin in account.get("coin", []):
            if coin["coin"] == SETTLE_COIN:
                equity = Decimal(coin["equity"])
                available = Decimal(account.get("totalAvailableBalance") or 0)
                return AccountBalance(equity=equity, available=min(available, equity))
        msg = f"no {SETTLE_COIN} balance in the account"
        raise ExchangeRejected(msg)

    async def closed_pnl(self, symbol: str, *, since: datetime) -> list[ClosedPnl]:
        now = self._now()
        closed: list[ClosedPnl] = []
        start = since
        while start < now:
            closed.extend(await self._pnl_window(symbol, start))
            start += PNL_WINDOW
        return sorted((p for p in closed if p.closed_at >= since), key=lambda p: p.closed_at)

    async def _pnl_window(self, symbol: str, start: datetime) -> list[ClosedPnl]:
        query = {
            "category": CATEGORY,
            "symbol": symbol,
            "startTime": str(to_ms(start)),
            "endTime": str(to_ms(start + PNL_WINDOW)),
            "limit": PNL_PAGE,
        }
        found: list[ClosedPnl] = []
        cursor = ""
        while True:
            params = {**query, "cursor": cursor} if cursor else query
            result = await self._client.get("/v5/position/closed-pnl", params, private=True)
            rows = result.get("list") or []
            found.extend(_closed_pnl(symbol, row) for row in rows)
            cursor = result.get("nextPageCursor") or ""
            if not cursor or not rows:
                return found


def _market_order(symbol: str, side: Side, client_order_id: str) -> dict[str, Any]:
    return {
        "category": CATEGORY,
        "symbol": symbol,
        "side": _WIRE_SIDE[side],
        "orderType": "Market",
        "positionIdx": ONE_WAY,
        "orderLinkId": client_order_id,
    }


def _placed(row: dict[str, Any]) -> PlacedOrder:
    state = str(row["orderStatus"])
    if state not in STATUS:
        msg = f"unknown Bybit order status {state!r}"
        raise ExchangeRejected(msg)
    return PlacedOrder(
        client_order_id=row["orderLinkId"],
        exchange_order_id=row.get("orderId") or None,
        status=STATUS[state],
        filled_qty=Decimal(row.get("cumExecQty") or 0),
        avg_price=_price_or_none(row.get("avgPrice") or ""),
    )


def _position(row: dict[str, Any]) -> Position:
    return Position(
        symbol=row["symbol"],
        side=_SIDES[row["side"]],
        size=Decimal(row["size"]),
        entry_price=Decimal(row["avgPrice"]),
        mark_price=Decimal(row["markPrice"]),
        stop_loss=_price_or_none(row.get("stopLoss") or ""),
        take_profit=_price_or_none(row.get("takeProfit") or ""),
        unrealized_pnl=Decimal(row["unrealisedPnl"] or 0),
    )


def _closed_pnl(symbol: str, row: dict[str, Any]) -> ClosedPnl:
    return ClosedPnl(
        symbol=symbol,
        order_id=row["orderId"],
        closed_at=from_ms(row["updatedTime"]),
        qty=Decimal(row["closedSize"]),
        entry_price=Decimal(row["avgEntryPrice"]),
        exit_price=Decimal(row["avgExitPrice"]),
        pnl=Decimal(row["closedPnl"]),
    )
