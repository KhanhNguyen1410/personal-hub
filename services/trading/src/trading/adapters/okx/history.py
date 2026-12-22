"""Public OKX market data for backtests: closed candles and instrument rules (no API key)."""

from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Final

import httpx

from trading.adapters.okx.parsing import (
    BAR,
    CLOSED,
    COL_CONFIRM,
    MS_PER_SECOND,
    candle_from_row,
    parse_instrument,
)
from trading.domain.errors import TradingError
from trading.domain.market import Candle, InstrumentRules

MAX_PAGE: Final = 300
OK_CODE: Final = "0"


class HistoryError(TradingError):
    """The public market-data endpoint failed or answered with an error."""


@dataclass(frozen=True, slots=True, kw_only=True)
class CandleQuery:
    """Which closed candles to download: `start <= open_at < end`; `page_size` exists for tests."""

    symbol: str
    start: datetime
    end: datetime
    page_size: int = MAX_PAGE


async def _get(http: httpx.AsyncClient, path: str, params: dict[str, str | int]) -> list[Any]:
    try:
        response = await http.get(path, params=params)
        response.raise_for_status()
        body = response.json()
    except (httpx.HTTPError, ValueError) as err:
        msg = f"GET {path} failed: {type(err).__name__}"
        raise HistoryError(msg) from err
    if body.get("code") != OK_CODE:
        msg = f"okx code {body.get('code')}: {body.get('msg')}"
        raise HistoryError(msg)
    data: list[Any] = body["data"]
    return data


def _ms(moment: datetime) -> int:
    return int(moment.timestamp() * MS_PER_SECOND)


async def download_candles(http: httpx.AsyncClient, query: CandleQuery) -> AsyncIterator[Candle]:
    """Closed 15m candles with `start <= open_at < end`, oldest first.

    OKX returns newest first; `after=<ts>` gives records strictly older than `ts`, so pages walk
    backwards from `end` and the next cursor is the oldest timestamp of the previous page.
    """
    collected: dict[datetime, Candle] = {}
    cursor = _ms(query.end)
    while True:
        params: dict[str, str | int] = {
            "instId": query.symbol,
            "bar": BAR,
            "after": cursor,
            "limit": query.page_size,
        }
        rows = await _get(http, "/api/v5/market/history-candles", params)
        if not rows:
            break
        # WATCH: confirm "0" là nến đang chạy; lấy nó thì backtest thấy giá chưa chốt.
        page = [candle_from_row(query.symbol, r) for r in rows if r[COL_CONFIRM] == CLOSED]
        collected.update({c.open_at: c for c in page})
        oldest = min(int(r[0]) for r in rows)
        if datetime.fromtimestamp(oldest / MS_PER_SECOND, tz=UTC) <= query.start:
            break
        cursor = oldest
    for open_at in sorted(collected):
        if query.start <= open_at < query.end:
            yield collected[open_at]


async def download_instrument(http: httpx.AsyncClient, *, symbol: str) -> InstrumentRules:
    """Tick size, quantity step, minimum quantity and max leverage of a SWAP, in coin units."""
    params: dict[str, str | int] = {"instType": "SWAP", "instId": symbol}
    rows = await _get(http, "/api/v5/public/instruments", params)
    if not rows:
        msg = f"no instrument {symbol}"
        raise HistoryError(msg)
    return parse_instrument(symbol, rows[0]).rules
