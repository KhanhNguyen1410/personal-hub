"""Hand-built Bybit v5 bodies and fake secret files for adapter tests."""

from pathlib import Path
from typing import Any, Final

import httpx

from trading.secrets import BybitCredentials

BASE: Final = "https://api-testnet.bybit.com"
TEST_KEY: Final = "test-api-key-0001"
TEST_SECRET: Final = "test-api-secret-0001"


def write_credentials(directory: Path) -> BybitCredentials:
    """Credentials read from fake secret files, the way Docker mounts the real ones."""
    (directory / "bybit_api_key").write_text(TEST_KEY, encoding="utf-8")
    (directory / "bybit_api_secret").write_text(TEST_SECRET, encoding="utf-8")
    return BybitCredentials(_secrets_dir=directory)


def answer(
    result: dict[str, Any] | None = None, *, code: int = 0, msg: str = "OK"
) -> httpx.Response:
    return httpx.Response(200, json={"retCode": code, "retMsg": msg, "result": result or {}})


def listing(*rows: Any, cursor: str = "") -> httpx.Response:
    return answer({"list": list(rows), "nextPageCursor": cursor})


def position_row(symbol: str = "BTCUSDT", **changes: str | int) -> dict[str, Any]:
    row: dict[str, Any] = {
        "symbol": symbol,
        "side": "Buy",
        "size": "0.01",
        "positionIdx": 0,
        "avgPrice": "97450.5",
        "markPrice": "97500",
        "stopLoss": "96500",
        "takeProfit": "99400",
        "unrealisedPnl": "0.495",
    }
    return {**row, **changes}


def order_row(link_id: str, status: str = "Filled", **changes: str) -> dict[str, Any]:
    row: dict[str, Any] = {
        "orderId": "9b1c-exchange-order",
        "orderLinkId": link_id,
        "orderStatus": status,
        "cumExecQty": "0.01",
        "avgPrice": "97450.5",
    }
    return {**row, **changes}
