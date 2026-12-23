"""Public Bybit market data for backtests: closed candles and instrument rules (no API key)."""

from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any, Final

import httpx

from trading.adapters.bybit.parsing import (
    CANDLE_INTERVAL,
    CATEGORY,
    INTERVAL,
    candle_from_row,
    is_closed,
    parse_instrument,
    to_ms,
)
from trading.domain.errors import TradingError
from trading.domain.market import Candle, InstrumentRules

MAX_PAGE: Final = 1000


class HistoryError(TradingError):
    """The public market-data endpoint failed or answered with an error."""


@dataclass(frozen=True, slots=True, kw_only=True)
class CandleQuery:
    """Which closed candles to download: `start <= open_at < end`; `page_size` exists for tests."""

    symbol: str
    start: datetime
    end: datetime
    page_size: int = MAX_PAGE


async def _rows(http: httpx.AsyncClient, path: str, params: dict[str, str | int]) -> list[Any]:
    try:
        response = await http.get(path, params={"category": CATEGORY, **params})
        response.raise_for_status()
        body = response.json(parse_float=Decimal)
    except (httpx.HTTPError, ValueError) as err:
        msg = f"GET {path} failed: {type(err).__name__}"
        raise HistoryError(msg) from err
    if body.get("retCode") != 0:
        msg = f"bybit retCode {body.get('retCode')}: {body.get('retMsg')}"
        raise HistoryError(msg)
    rows: list[Any] = body["result"]["list"]
    return rows


async def download_candles(http: httpx.AsyncClient, query: CandleQuery) -> AsyncIterator[Candle]:
    """Closed 15m candles with `start <= open_at < end`, oldest first.

    Bybit returns newest first and at most `limit` rows, so pages walk backwards from `end`.
    """
    collected: dict[datetime, Candle] = {}
    cursor = query.end - timedelta(milliseconds=1)
    while cursor >= query.start:
        params: dict[str, str | int] = {
            "symbol": query.symbol,
            "interval": INTERVAL,
            "start": to_ms(query.start),
            "end": to_ms(cursor),
            "limit": query.page_size,
        }
        rows = await _rows(http, "/v5/market/kline", params)
        if not rows:
            break
        page = [candle_from_row(query.symbol, row) for row in rows]
        collected.update({c.open_at: c for c in page})
        cursor = min(c.open_at for c in page) - timedelta(milliseconds=1)
    now = datetime.now(UTC)
    for open_at in sorted(collected):
        # WATCH: nến đang chạy bị bỏ; lấy nó thì backtest thấy giá chưa chốt.
        if query.start <= open_at < query.end and is_closed(
            collected[open_at], CANDLE_INTERVAL, now
        ):
            yield collected[open_at]


async def download_instrument(http: httpx.AsyncClient, *, symbol: str) -> InstrumentRules:
    """Tick size, quantity step, minimum quantity and max leverage of a linear contract."""
    rows = await _rows(http, "/v5/market/instruments-info", {"symbol": symbol})
    if not rows:
        msg = f"no instrument {symbol}"
        raise HistoryError(msg)
    return parse_instrument(symbol, rows[0])
