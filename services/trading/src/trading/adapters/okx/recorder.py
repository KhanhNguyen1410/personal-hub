"""Records real OKX responses as test fixtures (`record-fixtures`), without leaking secrets.

Public endpoints need no key. The private walk places the smallest possible order on Demo
Trading with a stop-loss and take-profit, looks at everything, cancels and closes it.
"""

import json
import re
from collections.abc import Iterable
from contextlib import suppress
from dataclasses import replace
from datetime import UTC, datetime
from decimal import ROUND_DOWN, Decimal
from pathlib import Path
from secrets import token_hex
from typing import Any, Final

from trading.adapters.okx.client import Call, OkxClient
from trading.adapters.okx.errors import check_body
from trading.adapters.okx.exchange import OkxExchange
from trading.adapters.okx.parsing import BAR
from trading.domain.errors import ExchangeRejected, TradingError
from trading.domain.market import EntryOrder, Side

SOURCE_KEY: Final = "_source"
RECORDED: Final = "recorded"
CANDLES_RECORDED: Final = 10
LEVERAGE: Final = 3
STOP_DISTANCE: Final = Decimal("0.05")
BELOW_MIN_DIVISOR: Final = 10
MIN_SECRET_LENGTH: Final = 8
# Account identifiers OKX echoes back; useless to tests and private to the owner.
PRIVATE_KEYS: Final = frozenset({"uid", "acctId", "mainUid", "ip", "label"})
FORBIDDEN_TEXT: Final = ("OK-ACCESS-", "apiKey", "passphrase")
# A Base64 HMAC-SHA256 signature: 43 characters then "=".
SIGNATURE_SHAPE: Final = re.compile(r"[A-Za-z0-9+/]{43}=")
POSITIONS: Final = ("GET", "/api/v5/account/positions")
ALGO_PENDING: Final = ("GET", "/api/v5/trade/orders-algo-pending")
MISSING_LINK_ID: Final = "hubneverplaced"
EPOCH: Final = datetime(1970, 1, 1, tzinfo=UTC)

Body = dict[str, Any]


class FixtureLeak(TradingError):  # noqa: N818 - says what was found
    """A response about to be saved contains a secret or something shaped like a signature."""


def sanitize(value: Any) -> Any:
    """Drop account identifiers at any depth."""
    if isinstance(value, dict):
        return {k: sanitize(v) for k, v in value.items() if k not in PRIVATE_KEYS}
    if isinstance(value, list):
        return [sanitize(v) for v in value]
    return value


def render_fixture(body: Body, *, secrets: Iterable[str]) -> str:
    """The file text for `body`, or `FixtureLeak` if it must not be written."""
    text = json.dumps({SOURCE_KEY: RECORDED, **sanitize(body)}, indent=2) + "\n"
    leaked = [s for s in secrets if len(s) >= MIN_SECRET_LENGTH and s in text]
    if leaked or SIGNATURE_SHAPE.search(text) or any(w in text for w in FORBIDDEN_TEXT):
        msg = "refusing to record a response that contains a secret or a signature"
        raise FixtureLeak(msg)
    return text


def write_fixture(directory: Path, name: str, body: Body, *, secrets: Iterable[str]) -> None:
    (directory / f"{name}.json").write_text(render_fixture(body, secrets=secrets), encoding="utf-8")


def write_all(directory: Path, bodies: dict[str, Body], *, secrets: Iterable[str]) -> list[str]:
    """Write every fixture or none: all are rendered (and checked) before the first file."""
    kept = tuple(secrets)
    rendered = {n: render_fixture(b, secrets=kept) for n, b in bodies.items()}
    for name, text in rendered.items():
        (directory / f"{name}.json").write_text(text, encoding="utf-8")
    return sorted(rendered)


async def _public(client: OkxClient, path: str, params: dict[str, str]) -> Body:
    body = await client.send(Call(method="GET", path=path, params=params))
    check_body(body)
    return body


async def record_public(client: OkxClient, out: Path, *, symbols: Iterable[str]) -> list[str]:
    """Ticker, candles and instruments of each symbol; no key needed."""
    bodies: dict[str, Body] = {}
    for symbol in symbols:
        by_id = {"instId": symbol}
        candles = {**by_id, "bar": BAR, "limit": str(CANDLES_RECORDED)}
        bodies[f"ticker_{symbol}"] = await _public(client, "/api/v5/market/ticker", by_id)
        bodies[f"candles_{symbol}"] = await _public(client, "/api/v5/market/candles", candles)
        instruments = {**by_id, "instType": "SWAP"}
        path = "/api/v5/public/instruments"
        bodies[f"instruments_{symbol}"] = await _public(client, path, instruments)
    return write_all(out, bodies, secrets=client.secret_values())


class _Tap:
    """Keeps the last raw body per endpoint while the exchange adapter does the real work."""

    def __init__(self) -> None:
        self._last: dict[tuple[str, str], Body] = {}

    def __call__(self, method: str, path: str, body: Body) -> None:
        self._last[(method, path)] = body

    def last(self, method: str, path: str) -> Body:
        return self._last[(method, path)]


def _round_to(price: Decimal, tick: Decimal) -> Decimal:
    return (price / tick).to_integral_value(rounding=ROUND_DOWN) * tick


async def record_private(client: OkxClient, out: Path, *, symbol: str) -> list[str]:
    """Walk one minimal trade on Demo Trading and save each raw answer. Needs credentials."""
    exchange = OkxExchange(client)
    tap = _Tap()
    client.tap = tap
    bodies: dict[str, Body] = {}
    try:
        await exchange.ensure_net_mode()
        bodies["account_config"] = tap.last("GET", "/api/v5/account/config")
        await exchange.set_leverage(symbol, LEVERAGE)
        bodies["set_leverage"] = tap.last("POST", "/api/v5/account/set-leverage")
        await exchange.equity()
        bodies["balance"] = tap.last("GET", "/api/v5/account/balance")
        await _walk_trade(exchange, tap, bodies, symbol)
    finally:
        client.tap = None
        await _close_leftovers(exchange, symbol)
    return write_all(out, bodies, secrets=client.secret_values())


async def _walk_trade(
    exchange: OkxExchange, tap: _Tap, bodies: dict[str, Body], symbol: str
) -> None:
    rules = await exchange.instrument(symbol)
    price = await exchange.last_price(symbol)
    entry = EntryOrder(
        symbol=symbol,
        side=Side.BUY,
        qty=rules.min_qty,
        stop_loss=_round_to(price * (1 - STOP_DISTANCE), rules.tick_size),
        take_profit=_round_to(price * (1 + STOP_DISTANCE), rules.tick_size),
        client_order_id=f"hubrec{token_hex(6)}",
    )
    too_small = replace(
        entry, qty=rules.min_qty / BELOW_MIN_DIVISOR, client_order_id=f"hubbad{token_hex(6)}"
    )
    with suppress(ExchangeRejected):
        await exchange.place_entry(too_small)
    bodies["order_error_below_min"] = tap.last("POST", "/api/v5/trade/order")
    await exchange.place_entry(entry)
    bodies["order_place"] = tap.last("POST", "/api/v5/trade/order")
    bodies["order_get"] = tap.last("GET", "/api/v5/trade/order")
    await exchange.positions()
    bodies["positions_open"] = tap.last(*POSITIONS)
    bodies["algo_pending_with_sl"] = tap.last(*ALGO_PENDING)
    await exchange.find_order(symbol, MISSING_LINK_ID)
    bodies["order_get_missing"] = tap.last("GET", "/api/v5/trade/order")
    bodies["orders_history"] = tap.last("GET", "/api/v5/trade/orders-history")
    await exchange.cancel_all()
    bodies["orders_pending"] = tap.last("GET", "/api/v5/trade/orders-pending")
    bodies["cancel_algos"] = tap.last("POST", "/api/v5/trade/cancel-algos")
    await exchange.close_position(symbol, f"hubclose{token_hex(6)}")
    bodies["close_position"] = tap.last("POST", "/api/v5/trade/close-position")
    await exchange.positions()
    bodies["positions_empty"] = tap.last(*POSITIONS)
    bodies["algo_pending_empty"] = tap.last(*ALGO_PENDING)
    await exchange.closed_pnl(symbol, since=EPOCH)
    bodies["positions_history"] = tap.last("GET", "/api/v5/account/positions-history")


async def _close_leftovers(exchange: OkxExchange, symbol: str) -> None:
    """If the walk died with a position open, do not leave it on the account."""
    if any(p.symbol == symbol for p in await exchange.positions()):
        await exchange.cancel_all()
        await exchange.close_position(symbol, f"hubclean{token_hex(6)}")
