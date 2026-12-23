"""Records real Bybit testnet responses as test fixtures (`record-fixtures`), without secrets.

Public endpoints need no key. The private walk places the smallest possible order on the testnet
with a stop-loss and take-profit, looks at everything, cancels and closes it.
"""

import asyncio
import json
import re
from collections.abc import Iterable
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import ROUND_DOWN, Decimal
from pathlib import Path
from secrets import token_hex
from typing import Any, Final

from trading.adapters.bybit.client import BybitClient, Call
from trading.adapters.bybit.errors import check_body
from trading.adapters.bybit.exchange import BybitExchange
from trading.adapters.bybit.parsing import CATEGORY, INTERVAL
from trading.domain.errors import ExchangeRejected, TradingError
from trading.domain.market import EntryOrder, Side

SOURCE_KEY: Final = "_source"
RECORDED: Final = "recorded"
CANDLES_RECORDED: Final = 10
LEVERAGE: Final = 3
STOP_DISTANCE: Final = Decimal("0.05")
BELOW_MIN_DIVISOR: Final = 10
MIN_SECRET_LENGTH: Final = 8
# Account identifiers; a cursor can embed one. Useless to tests and private to the owner.
PRIVATE_KEYS: Final = frozenset(
    {"userId", "userID", "uid", "accountId", "nextPageCursor", "ip", "note"}
)
FORBIDDEN_TEXT: Final = ("X-BAPI-", "apiKey")
# A hex HMAC-SHA256 signature.
SIGNATURE_SHAPE: Final = re.compile(r"(?<![0-9a-fA-F])[0-9a-fA-F]{64}(?![0-9a-fA-F])")
MISSING_LINK_ID: Final = "hubneverplaced"
# The exchange books a closed position a moment after the fill.
PNL_ATTEMPTS: Final = 20
PNL_PAUSE_SECONDS: Final = 1.0
CLOCK_MARGIN: Final = timedelta(minutes=1)
REALTIME: Final = ("GET", "/v5/order/realtime")
HISTORY: Final = ("GET", "/v5/order/history")
CREATE: Final = ("POST", "/v5/order/create")
POSITIONS: Final = ("GET", "/v5/position/list")
LEVERAGE_CALL: Final = ("POST", "/v5/position/set-leverage")

Body = dict[str, Any]


class FixtureLeak(TradingError):  # noqa: N818 - says what was found
    """A response about to be saved contains a secret or something shaped like a signature."""


class AccountNotFlat(TradingError):  # noqa: N818 - says what was found
    """The private walk was asked on an account that already has a position or an open order."""


def sanitize(value: Any) -> Any:
    """Drop account identifiers at any depth."""
    if isinstance(value, dict):
        return {k: sanitize(v) for k, v in value.items() if k not in PRIVATE_KEYS}
    if isinstance(value, list):
        return [sanitize(v) for v in value]
    return value


def render_fixture(body: Body, *, secrets: Iterable[str]) -> str:
    """The file text for `body`, or `FixtureLeak` if it must not be written."""
    raw = json.dumps(body)
    text = json.dumps({SOURCE_KEY: RECORDED, **sanitize(body)}, indent=2) + "\n"
    # WATCH: tìm secret trong thân THÔ (trước khi sanitize): sàn mà vọng lại key thì phải dừng và
    # xem, không chỉ cắt trường đó đi.
    leaked = [s for s in secrets if len(s) >= MIN_SECRET_LENGTH and s in raw]
    if leaked or SIGNATURE_SHAPE.search(text) or any(w in text for w in FORBIDDEN_TEXT):
        msg = "refusing to record a response that contains a secret or a signature"
        raise FixtureLeak(msg)
    return text


def write_all(directory: Path, bodies: dict[str, Body], *, secrets: Iterable[str]) -> list[str]:
    """Write every fixture or none: all are rendered (and checked) before the first file."""
    kept = tuple(secrets)
    rendered = {n: render_fixture(b, secrets=kept) for n, b in bodies.items()}
    for name, text in rendered.items():
        (directory / f"{name}.json").write_text(text, encoding="utf-8")
    return sorted(rendered)


async def _public(client: BybitClient, path: str, params: dict[str, str]) -> Body:
    query = {"category": CATEGORY, **params}
    body = await client.send(Call(method="GET", path=path, params=query))
    check_body(body)
    return body


async def record_public(client: BybitClient, out: Path, *, symbols: Iterable[str]) -> list[str]:
    """Ticker, candles and instruments of each symbol; no key needed."""
    bodies: dict[str, Body] = {}
    for symbol in symbols:
        by_symbol = {"symbol": symbol}
        candles = {**by_symbol, "interval": INTERVAL, "limit": str(CANDLES_RECORDED)}
        bodies[f"tickers_{symbol}"] = await _public(client, "/v5/market/tickers", by_symbol)
        bodies[f"kline_{symbol}"] = await _public(client, "/v5/market/kline", candles)
        path = "/v5/market/instruments-info"
        bodies[f"instruments_{symbol}"] = await _public(client, path, by_symbol)
    return write_all(out, bodies, secrets=client.secret_values())


class _Walk:
    """One minimal trade; `keep` saves the last raw body of an endpoint under a fixture name."""

    def __init__(self, client: BybitClient, symbol: str) -> None:
        self.exchange = BybitExchange(client)
        self.client = client
        self.symbol = symbol
        self.bodies: dict[str, Body] = {}
        self._last: dict[tuple[str, str], Body] = {}

    def tap(self, method: str, path: str, body: Body) -> None:
        self._last[(method, path)] = body

    def keep(self, name: str, endpoint: tuple[str, str]) -> None:
        self.bodies[name] = self._last[endpoint]

    async def account(self) -> None:
        await self.exchange.ensure_one_way_mode((self.symbol,))
        self.keep("position_flat", POSITIONS)
        await self.exchange.set_leverage(self.symbol, LEVERAGE - 1)
        await self.exchange.set_leverage(self.symbol, LEVERAGE)
        self.keep("set_leverage", LEVERAGE_CALL)
        await self.exchange.set_leverage(self.symbol, LEVERAGE)
        self.keep("set_leverage_unchanged", LEVERAGE_CALL)
        await self.exchange.equity()
        self.keep("wallet_balance", ("GET", "/v5/account/wallet-balance"))

    async def entry(self) -> EntryOrder:
        rules = await self.exchange.instrument(self.symbol)
        price = await self.exchange.last_price(self.symbol)

        def on_tick(value: Decimal) -> Decimal:
            ticks = (value / rules.tick_size).to_integral_value(rounding=ROUND_DOWN)
            return ticks * rules.tick_size

        entry = EntryOrder(
            symbol=self.symbol,
            side=Side.BUY,
            qty=rules.min_qty,
            stop_loss=on_tick(price * (1 - STOP_DISTANCE)),
            take_profit=on_tick(price * (1 + STOP_DISTANCE)),
            client_order_id=f"hubrec{token_hex(6)}",
        )
        too_small = replace(
            entry, qty=rules.min_qty / BELOW_MIN_DIVISOR, client_order_id=f"hubbad{token_hex(6)}"
        )
        try:
            await self.exchange.place_entry(too_small)
        except ExchangeRejected:
            self.keep("order_error_below_min", CREATE)
        await self.exchange.place_entry(entry)
        self.keep("order_place", CREATE)
        self.keep("order_realtime", REALTIME)
        return entry

    async def look(self, entry: EntryOrder) -> None:
        await self.exchange.positions()
        self.keep("positions_open", POSITIONS)
        await self.exchange.find_order(self.symbol, MISSING_LINK_ID)
        self.keep("order_realtime_missing", REALTIME)
        self.keep("order_history_missing", HISTORY)
        query = {"category": CATEGORY, "settleCoin": "USDT"}
        await self.client.get("/v5/order/realtime", query, private=True)
        self.keep("open_orders_tpsl", REALTIME)
        history = {"category": CATEGORY, "symbol": self.symbol}
        history["orderLinkId"] = entry.client_order_id
        await self.client.get("/v5/order/history", history, private=True)
        self.keep("order_history", HISTORY)

    async def unwind(self, started: datetime) -> None:
        await self.exchange.cancel_all()
        self.keep("cancel_all", ("POST", "/v5/order/cancel-all"))
        await self.exchange.close_position(self.symbol, f"hubclose{token_hex(6)}")
        self.keep("close_place", CREATE)
        self.keep("close_realtime", REALTIME)
        await self.exchange.positions()
        self.keep("positions_empty", POSITIONS)
        # The position's TP/SL survive `cancel_all`; the exchange drops them with the position.
        await self.exchange.has_open_orders()
        self.keep("open_orders_empty", REALTIME)
        for _ in range(PNL_ATTEMPTS):
            if await self.exchange.closed_pnl(self.symbol, since=started):
                break
            await asyncio.sleep(PNL_PAUSE_SECONDS)
        self.keep("closed_pnl", ("GET", "/v5/position/closed-pnl"))

    async def reduce_only_on_flat(self) -> None:
        # WATCH: reduceOnly trên vị thế đã hết không thể mở vị thế; ghi lại mã lỗi thật của sàn.
        rules = await self.exchange.instrument(self.symbol)
        body = {
            "category": CATEGORY,
            "symbol": self.symbol,
            "side": "Sell",
            "orderType": "Market",
            "qty": str(rules.min_qty),
            "positionIdx": 0,
            "reduceOnly": True,
        }
        call = Call(method="POST", path="/v5/order/create", body=body, private=True)
        self.bodies["order_error_reduce_only_flat"] = await self.client.send(call)


async def record_private(client: BybitClient, out: Path, *, symbol: str) -> list[str]:
    """Walk one minimal trade on the testnet and save each raw answer. Needs credentials.

    Raises:
        AccountNotFlat: a position or an open order exists; nothing was sent.
    """
    walk = _Walk(client, symbol)
    # WATCH: kiểm TRƯỚC khối `try`: `_close_leftovers` ở `finally` đóng vị thế của symbol, kể cả vị
    # thế thật của worker.
    await _require_flat(walk.exchange)
    client.tap = walk.tap
    started = datetime.now(UTC) - CLOCK_MARGIN
    try:
        await walk.account()
        entry = await walk.entry()
        await walk.look(entry)
        await walk.unwind(started)
        await walk.reduce_only_on_flat()
    finally:
        client.tap = None
        await _close_leftovers(walk.exchange, symbol)
    return write_all(out, walk.bodies, secrets=client.secret_values())


async def _require_flat(exchange: BybitExchange) -> None:
    if await exchange.positions() or await exchange.has_open_orders():
        msg = "the account has a position or an open order; close it before recording fixtures"
        raise AccountNotFlat(msg)


async def _close_leftovers(exchange: BybitExchange, symbol: str) -> None:
    """If the walk died with a position open, do not leave it on the account."""
    if any(p.symbol == symbol for p in await exchange.positions()):
        await exchange.cancel_all()
        await exchange.close_position(symbol, f"hubclean{token_hex(6)}")
