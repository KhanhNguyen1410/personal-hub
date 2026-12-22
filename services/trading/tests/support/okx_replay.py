"""Replays the OKX fixtures through `respx`, with just enough state for a trade round trip.

The fixtures are static JSON, but the contract tests walk through place → position → cancel →
close, so the replay remembers three facts: is a position open, are the algo orders cancelled,
which `clOrdId` were placed.
"""

import json
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any, Final

import httpx
import respx
from okx_fixtures import load_fixture

from trading.domain.market import EntryOrder, Side
from trading.secrets import OkxCredentials

BASE: Final = "https://openapi.okx.com"
SYMBOL: Final = "BTC-USDT-SWAP"
TEST_KEY: Final = "test-api-key-0001"
TEST_SECRET: Final = "test-api-secret-0001"
TEST_PASSPHRASE: Final = "test-passphrase-0001"
# 0.01 BTC = 1 contract; SL and TP match `algo_pending_with_sl` and `positions_open`.
ENTRY: Final = EntryOrder(
    symbol=SYMBOL,
    side=Side.BUY,
    qty=Decimal("0.01"),
    stop_loss=Decimal(96500),
    take_profit=Decimal(99400),
    client_order_id="hubtest0001",
)
ABSENT_BODY: Final = {"code": "51023", "msg": "Position does not exist", "data": []}


def write_credentials(directory: Path) -> OkxCredentials:
    """Credentials read from fake secret files, the way Docker mounts the real ones."""
    values = {"api_key": TEST_KEY, "api_secret": TEST_SECRET, "api_passphrase": TEST_PASSPHRASE}
    for name, value in values.items():
        (directory / f"okx_{name}").write_text(value, encoding="utf-8")
    return OkxCredentials(_secrets_dir=directory)


def _json(body: dict[str, Any]) -> httpx.Response:
    return httpx.Response(200, json=body)


def _link_id(body: dict[str, Any], client_order_id: str) -> dict[str, Any]:
    for row in body["data"]:
        if "clOrdId" in row:
            row["clOrdId"] = client_order_id
    return body


@dataclass(slots=True)
class OkxReplay:
    position_open: bool = False
    algos_cancelled: bool = False
    placed: set[str] = field(default_factory=set)
    reject_next_with: str | None = None

    def place(self, request: httpx.Request) -> httpx.Response:
        if self.reject_next_with is not None:
            name, self.reject_next_with = self.reject_next_with, None
            return _json(load_fixture(name))
        link = json.loads(request.content)["clOrdId"]
        self.placed.add(link)
        self.position_open, self.algos_cancelled = True, False
        return _json(_link_id(load_fixture("order_place"), link))

    def get_order(self, request: httpx.Request) -> httpx.Response:
        link = request.url.params["clOrdId"]
        if link not in self.placed:
            return _json(load_fixture("order_get_missing"))
        return _json(_link_id(load_fixture("order_get"), link))

    def close(self, request: httpx.Request) -> httpx.Response:
        if not self.position_open:
            return _json(ABSENT_BODY)
        link = json.loads(request.content)["clOrdId"]
        self.placed.add(link)
        self.position_open, self.algos_cancelled = False, True
        return _json(_link_id(load_fixture("close_position"), link))

    def positions(self, _: httpx.Request) -> httpx.Response:
        return _json(load_fixture("positions_open" if self.position_open else "positions_empty"))

    def algo_pending(self, _: httpx.Request) -> httpx.Response:
        live = self.position_open and not self.algos_cancelled
        return _json(load_fixture("algo_pending_with_sl" if live else "algo_pending_empty"))

    def cancel_algos(self, _: httpx.Request) -> httpx.Response:
        self.algos_cancelled = True
        return _json(load_fixture("cancel_algos"))


def _by_symbol(prefix: str) -> Any:
    def answer(request: httpx.Request) -> httpx.Response:
        return _json(load_fixture(f"{prefix}_{request.url.params['instId']}"))

    return answer


def _static(name: str) -> Any:
    def answer(_: httpx.Request) -> httpx.Response:
        return _json(load_fixture(name))

    return answer


def replay_router(router: respx.MockRouter) -> OkxReplay:
    """Mount every OKX endpoint the adapter uses on `router`; returns the state to steer it."""
    replay = OkxReplay()
    get = {
        "market/ticker": _by_symbol("ticker"),
        "market/candles": _by_symbol("candles"),
        "public/instruments": _by_symbol("instruments"),
        "account/config": _static("account_config"),
        "account/balance": _static("balance"),
        "account/positions-history": _static("positions_history"),
        "account/positions": replay.positions,
        "trade/order": replay.get_order,
        "trade/orders-history": _static("orders_history"),
        "trade/orders-pending": _static("orders_pending"),
        "trade/orders-algo-pending": replay.algo_pending,
    }
    post = {
        "account/set-leverage": _static("set_leverage"),
        "trade/order": replay.place,
        "trade/close-position": replay.close,
        "trade/cancel-batch-orders": _static("cancel_batch_orders"),
        "trade/cancel-algos": replay.cancel_algos,
    }
    for path, answer in get.items():
        router.get(f"{BASE}/api/v5/{path}").mock(side_effect=answer)
    for path, answer in post.items():
        router.post(f"{BASE}/api/v5/{path}").mock(side_effect=answer)
    return replay
