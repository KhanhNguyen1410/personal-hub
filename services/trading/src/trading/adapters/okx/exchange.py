"""`OkxExchange`: the three exchange ports over OKX v5 REST.

WATCH: OKX sizes SWAP orders in contracts; the domain works in coin. Every conversion
(`sz = qty / ctVal`, `qty = pos × ctVal`) happens in this file and nowhere else, with `ctVal`
read from the instruments endpoint and cached per symbol, never hardcoded.
"""

from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from itertools import batched
from typing import Any, Final

from trading.adapters.okx.client import Call, OkxClient
from trading.adapters.okx.errors import check_body, error_for
from trading.adapters.okx.parsing import (
    BAR,
    CLOSED,
    COL_CONFIRM,
    MS_PER_SECOND,
    Instrument,
    candle_from_row,
    parse_instrument,
)
from trading.domain.errors import (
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

MARGIN_MODE: Final = "cross"
INST_TYPE: Final = "SWAP"
QUOTE_CCY: Final = "USDT"
NET_MODE: Final = "net_mode"
ORDER_NOT_FOUND: Final = "51603"
# 51400-51402, 51410: filled, cancelled, missing or already being cancelled: nothing left to cancel.
ALREADY_GONE_CODES: Final = frozenset({"51400", "51401", "51402", "51410"})
ALGO_TYPES: Final = "oco,conditional"
HISTORY_PAGE: Final = "100"
CANCEL_BATCH: Final = 20
CANCEL_ALGO_BATCH: Final = 10
MAX_CANCEL_PASSES: Final = 10
STATUS: Final[dict[str, OrderStatus]] = {
    "live": "new",
    "partially_filled": "partially_filled",
    "filled": "filled",
    "canceled": "cancelled",
    "mmp_canceled": "cancelled",
}


@dataclass(frozen=True, slots=True, kw_only=True)
class _Cancellable:
    """How to list and cancel one kind of pending order."""

    list_path: str
    list_params: dict[str, str]
    cancel_path: str
    batch_size: int
    id_key: str


def _count_cancelled(rows: list[Any]) -> int:
    """Rows cancelled by a batch; a row that failed for any other reason raises.

    WATCH: kill switch dựa vào `cancel_all`: hoặc huỷ hết những gì đã liệt kê, hoặc ném lỗi để
    activity thử lại. Lệnh đã khớp/đã huỷ/không còn thì coi là xong, vì không còn gì để huỷ.
    """
    cancelled = 0
    for row in rows:
        code = row["sCode"]
        if code == "0":
            cancelled += 1
        elif code not in ALREADY_GONE_CODES:
            raise error_for(code, str(row.get("sMsg", "")))
    return cancelled


def _plain(value: Decimal) -> str:
    """`96500` not `9.65E+4`: OKX rejects exponent notation."""
    return format(value.normalize(), "f")


def _optional(text: str) -> Decimal | None:
    return Decimal(text) if text else None


class OkxExchange:
    def __init__(self, client: OkxClient) -> None:
        self._client = client
        self._instruments: dict[str, Instrument] = {}

    # --- startup check ---------------------------------------------------------------------
    async def ensure_net_mode(self) -> None:
        [config] = await self._client.get("/api/v5/account/config", private=True)
        if config["posMode"] != NET_MODE:
            msg = f"OKX position mode is {config['posMode']!r}; set One-way (net) in Demo Trading"
            raise PositionModeUnsupported(msg)

    # --- MarketDataReader ------------------------------------------------------------------
    async def closed_candles(self, symbol: str, *, limit: int) -> list[Candle]:
        params = {"instId": symbol, "bar": BAR, "limit": str(limit)}
        rows = await self._client.get("/api/v5/market/candles", params)
        # WATCH: OKX trả mới nhất trước và cho cả nến đang chạy (confirm "0"); bỏ nó rồi đảo chiều.
        closed = [candle_from_row(symbol, r) for r in rows if r[COL_CONFIRM] == CLOSED]
        return closed[::-1]

    async def last_price(self, symbol: str) -> Decimal:
        [row] = await self._client.get("/api/v5/market/ticker", {"instId": symbol})
        return Decimal(row["last"])

    async def instrument(self, symbol: str) -> InstrumentRules:
        return (await self._instrument(symbol)).rules

    async def _instrument(self, symbol: str) -> Instrument:
        if symbol not in self._instruments:
            params = {"instType": INST_TYPE, "instId": symbol}
            rows = await self._client.get("/api/v5/public/instruments", params)
            if not rows:
                msg = f"no instrument {symbol}"
                raise ExchangeRejected(msg)
            self._instruments[symbol] = parse_instrument(symbol, rows[0])
        return self._instruments[symbol]

    # --- OrderPlacer -----------------------------------------------------------------------
    async def set_leverage(self, symbol: str, leverage: int) -> None:
        body = {"instId": symbol, "lever": str(leverage), "mgnMode": MARGIN_MODE}
        await self._client.post("/api/v5/account/set-leverage", body)

    async def place_entry(self, order: EntryOrder) -> PlacedOrder:
        ensure_client_order_id(order.client_order_id)
        instrument = await self._instrument(order.symbol)  # nothing sent yet: plain errors are safe
        body = {
            "instId": order.symbol,
            "tdMode": MARGIN_MODE,
            "side": order.side.value,
            "ordType": "market",
            "sz": _plain(order.qty / instrument.contract_value),
            "clOrdId": order.client_order_id,
            "attachAlgoOrds": [
                {
                    "slTriggerPx": _plain(order.stop_loss),
                    "slOrdPx": "-1",
                    "slTriggerPxType": "mark",
                    "tpTriggerPx": _plain(order.take_profit),
                    "tpOrdPx": "-1",
                    "tpTriggerPxType": "mark",
                }
            ],
        }
        rows = await self._send_order("/api/v5/trade/order", body)
        return await self._after_accept(order.symbol, order.client_order_id, rows[0].get("ordId"))

    async def close_position(self, symbol: str, client_order_id: str) -> PlacedOrder:
        ensure_client_order_id(client_order_id)
        body = {
            "instId": symbol,
            "mgnMode": MARGIN_MODE,
            "autoCxl": True,
            "clOrdId": client_order_id,
        }
        await self._send_order("/api/v5/trade/close-position", body)
        # close-position answers without fill data, so ask for the order by its link id.
        return await self._after_accept(symbol, client_order_id, None)

    async def _send_order(self, path: str, body: dict[str, Any]) -> list[Any]:
        try:
            return await self._client.post(path, body)
        except ExchangeUnavailable as err:
            # WATCH: từ lúc request rời máy, mọi lỗi "thử lại được" đều thành "không rõ kết quả":
            # lệnh có thể đã vào sổ. Người gọi tra theo clOrdId, không gửi lại.
            msg = f"order outcome unknown ({err})"
            raise OrderOutcomeUnknown(msg, code=err.code) from err

    async def _after_accept(
        self, symbol: str, client_order_id: str, exchange_order_id: str | None
    ) -> PlacedOrder:
        """Fill details of an order the exchange accepted; never fails the whole call."""
        try:
            found = await self.find_order(symbol, client_order_id)
        except ExchangeError:
            found = None
        if found is not None:
            return found
        return PlacedOrder(
            client_order_id=client_order_id,
            exchange_order_id=exchange_order_id or None,
            status="new",
            filled_qty=Decimal(0),
            avg_price=None,
        )

    async def find_order(self, symbol: str, client_order_id: str) -> PlacedOrder | None:
        ct_val = (await self._instrument(symbol)).contract_value
        params = {"instId": symbol, "clOrdId": client_order_id}
        try:
            rows = await self._client.get("/api/v5/trade/order", params, private=True)
        except ExchangeRejected as err:
            if err.code != ORDER_NOT_FOUND:
                raise
            rows = []
        if not rows:
            history = {"instType": INST_TYPE, "instId": symbol, "limit": HISTORY_PAGE}
            rows = await self._client.get("/api/v5/trade/orders-history", history, private=True)
        for row in rows:
            if row.get("clOrdId") == client_order_id:
                return self._placed(row, ct_val)
        return None

    @staticmethod
    def _placed(row: dict[str, Any], ct_val: Decimal) -> PlacedOrder:
        state = str(row["state"])
        if state not in STATUS:
            msg = f"unknown OKX order state {state!r}"
            raise ExchangeRejected(msg)
        return PlacedOrder(
            client_order_id=row["clOrdId"],
            exchange_order_id=row.get("ordId") or None,
            status=STATUS[state],
            filled_qty=Decimal(row.get("accFillSz") or 0) * ct_val,
            avg_price=_optional(row.get("avgPx") or ""),
        )

    async def cancel_all(self) -> int:
        orders = _Cancellable(
            list_path="/api/v5/trade/orders-pending",
            list_params={"instType": INST_TYPE},
            cancel_path="/api/v5/trade/cancel-batch-orders",
            batch_size=CANCEL_BATCH,
            id_key="ordId",
        )
        algos = _Cancellable(
            list_path="/api/v5/trade/orders-algo-pending",
            list_params={"instType": INST_TYPE, "ordType": ALGO_TYPES},
            cancel_path="/api/v5/trade/cancel-algos",
            batch_size=CANCEL_ALGO_BATCH,
            id_key="algoId",
        )
        return await self._cancel_listed(orders) + await self._cancel_listed(algos)

    async def _cancel_listed(self, kind: _Cancellable) -> int:
        """Cancel everything `kind` lists; stops when a listing has nothing new to cancel."""
        seen: set[str] = set()
        cancelled = 0
        for _ in range(MAX_CANCEL_PASSES):
            rows = await self._client.get(kind.list_path, kind.list_params, private=True)
            fresh = [r for r in rows if r[kind.id_key] not in seen]
            if not fresh:
                break
            seen.update(r[kind.id_key] for r in fresh)
            for chunk in batched(fresh, kind.batch_size, strict=False):
                body = [{"instId": r["instId"], kind.id_key: r[kind.id_key]} for r in chunk]
                call = Call(method="POST", path=kind.cancel_path, body=body, private=True)
                answer = await self._client.send(call)
                cancelled += _count_cancelled(check_body(answer, lenient=True))
        return cancelled

    # --- PositionReader --------------------------------------------------------------------
    async def positions(self) -> list[Position]:
        rows = await self._client.get(
            "/api/v5/account/positions", {"instType": INST_TYPE}, private=True
        )
        stops = await self._stops()
        found: list[Position] = []
        for row in rows:
            contracts = Decimal(row["pos"])
            if contracts == 0:
                continue
            ct_val = (await self._instrument(row["instId"])).contract_value
            stop_loss, take_profit = stops.get(row["instId"], (None, None))
            found.append(
                Position(
                    symbol=row["instId"],
                    side=Side.BUY if contracts > 0 else Side.SELL,
                    size=abs(contracts) * ct_val,
                    entry_price=Decimal(row["avgPx"]),
                    mark_price=Decimal(row["markPx"]),
                    stop_loss=stop_loss,
                    take_profit=take_profit,
                    unrealized_pnl=Decimal(row["upl"]),
                )
            )
        return found

    async def _stops(self) -> dict[str, tuple[Decimal | None, Decimal | None]]:
        # WATCH: SL/TP gắn kèm lệnh nằm trong lệnh algo, `closeOrderAlgo` của vị thế có thể rỗng.
        params = {"instType": INST_TYPE, "ordType": ALGO_TYPES}
        rows = await self._client.get("/api/v5/trade/orders-algo-pending", params, private=True)
        stops: dict[str, tuple[Decimal | None, Decimal | None]] = {}
        for row in rows:
            known_sl, known_tp = stops.get(row["instId"], (None, None))
            stops[row["instId"]] = (
                known_sl or _optional(row.get("slTriggerPx") or ""),
                known_tp or _optional(row.get("tpTriggerPx") or ""),
            )
        return stops

    async def equity(self) -> AccountBalance:
        rows = await self._client.get("/api/v5/account/balance", {"ccy": QUOTE_CCY}, private=True)
        # WATCH: `totalEq` tính bằng USD gồm cả coin khác; số dư USDT mới là vốn của chiến lược.
        for detail in rows[0].get("details", []):
            if detail["ccy"] == QUOTE_CCY:
                return AccountBalance(
                    equity=Decimal(detail["eq"]), available=Decimal(detail["availBal"])
                )
        msg = f"no {QUOTE_CCY} balance in the account"
        raise ExchangeRejected(msg)

    async def closed_pnl(self, symbol: str, *, since: datetime) -> list[ClosedPnl]:
        ct_val = (await self._instrument(symbol)).contract_value
        params = {"instType": INST_TYPE, "instId": symbol, "limit": HISTORY_PAGE}
        rows = await self._client.get("/api/v5/account/positions-history", params, private=True)
        closed: list[ClosedPnl] = []
        for row in rows:
            closed_at = datetime.fromtimestamp(int(row["uTime"]) / MS_PER_SECOND, tz=UTC)
            if closed_at < since:
                continue
            closed.append(
                ClosedPnl(
                    symbol=symbol,
                    # positions-history has no order id; `posId` is the stable key of the close.
                    order_id=row["posId"],
                    closed_at=closed_at,
                    qty=Decimal(row["closeTotalPos"]) * ct_val,
                    entry_price=Decimal(row["openAvgPx"]),
                    exit_price=Decimal(row["closeAvgPx"]),
                    pnl=Decimal(row["realizedPnl"]),
                )
            )
        return closed
