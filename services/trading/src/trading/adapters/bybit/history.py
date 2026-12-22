"""Public Bybit market data for backtests: closed candles and instrument rules (no API key)."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any, Final

import httpx

from trading.domain.errors import TradingError
from trading.domain.market import Candle, InstrumentRules

CANDLE_INTERVAL: Final = timedelta(minutes=15)
INTERVAL_PARAM: Final = "15"
MAX_PAGE: Final = 1000
MS_PER_SECOND: Final = 1000


class HistoryError(TradingError):
    """The public market-data endpoint answered with an error."""


def _result(response: httpx.Response) -> dict[str, Any]:
    response.raise_for_status()
    body = response.json()
    if body.get("retCode") != 0:
        msg = f"bybit retCode {body.get('retCode')}: {body.get('retMsg')}"
        raise HistoryError(msg)
    result: dict[str, Any] = body["result"]
    return result


def _candle(symbol: str, row: list[str]) -> Candle:
    return Candle(
        symbol=symbol,
        open_at=datetime.fromtimestamp(int(row[0]) / MS_PER_SECOND, tz=UTC),
        open=Decimal(row[1]),
        high=Decimal(row[2]),
        low=Decimal(row[3]),
        close=Decimal(row[4]),
        volume=Decimal(row[5]),
    )


def _ms(moment: datetime) -> int:
    return int(moment.timestamp() * MS_PER_SECOND)


async def download_candles(  # noqa: PLR0913 - keyword-only; `page_size`, `now` exist for tests
    http: httpx.AsyncClient,
    *,
    symbol: str,
    start: datetime,
    end: datetime,
    page_size: int = MAX_PAGE,
    now: datetime | None = None,
) -> AsyncIterator[Candle]:
    """Closed 15m candles with `start <= open_at < end`, oldest first.

    Bybit returns newest first and at most `limit` rows, so pages walk backwards from `end`.
    """
    clock = datetime.now(UTC) if now is None else now
    collected: list[Candle] = []
    cursor_end = end - timedelta(milliseconds=1)
    while cursor_end >= start:
        params: dict[str, str | int] = {
            "category": "linear",
            "symbol": symbol,
            "interval": INTERVAL_PARAM,
            "start": _ms(start),
            "end": _ms(cursor_end),
            "limit": page_size,
        }
        rows = _result(await http.get("/v5/market/kline", params=params))["list"]
        if not rows:
            break
        page = [_candle(symbol, row) for row in rows]
        collected.extend(page)
        cursor_end = min(c.open_at for c in page) - timedelta(milliseconds=1)
    # WATCH: Bybit đưa cả nến đang chạy; chỉ lấy nến đã đóng, nếu không backtest thấy giá chưa chốt.
    closed = (
        c
        for c in sorted(collected, key=lambda c: c.open_at)
        if start <= c.open_at < end and c.open_at + CANDLE_INTERVAL <= clock
    )
    for candle in closed:
        yield candle


async def download_instrument(http: httpx.AsyncClient, *, symbol: str) -> InstrumentRules:
    """Tick size, quantity step, minimum quantity and max leverage of a linear contract."""
    params = {"category": "linear", "symbol": symbol}
    rows = _result(await http.get("/v5/market/instruments-info", params=params))["list"]
    if not rows:
        msg = f"no instrument {symbol}"
        raise HistoryError(msg)
    item = rows[0]
    return InstrumentRules(
        symbol=symbol,
        tick_size=Decimal(item["priceFilter"]["tickSize"]),
        qty_step=Decimal(item["lotSizeFilter"]["qtyStep"]),
        min_qty=Decimal(item["lotSizeFilter"]["minOrderQty"]),
        max_leverage=Decimal(item["leverageFilter"]["maxLeverage"]),
    )
