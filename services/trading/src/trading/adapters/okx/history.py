"""Public OKX market data for backtests: closed candles and instrument rules (no API key)."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Final

import httpx

from trading.domain.errors import TradingError
from trading.domain.market import Candle, InstrumentRules

BAR: Final = "15m"
MAX_PAGE: Final = 300
MS_PER_SECOND: Final = 1000
OK_CODE: Final = "0"
CLOSED: Final = "1"
# Chỉ số cột của dòng nến OKX: [ts, o, h, l, c, vol, volCcy, volCcyQuote, confirm].
COL_CONFIRM: Final = 8


class HistoryError(TradingError):
    """The public market-data endpoint answered with an error."""


def _data(response: httpx.Response) -> list[Any]:
    response.raise_for_status()
    body = response.json()
    if body.get("code") != OK_CODE:
        msg = f"okx code {body.get('code')}: {body.get('msg')}"
        raise HistoryError(msg)
    data: list[Any] = body["data"]
    return data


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


async def download_candles(  # noqa: PLR0913 - keyword-only; `page_size` exists for tests
    http: httpx.AsyncClient,
    *,
    symbol: str,
    start: datetime,
    end: datetime,
    page_size: int = MAX_PAGE,
) -> AsyncIterator[Candle]:
    """Closed 15m candles with `start <= open_at < end`, oldest first.

    OKX returns newest first; `after=<ts>` gives records strictly older than `ts`, so pages walk
    backwards from `end` and the next cursor is the oldest timestamp of the previous page.
    """
    collected: dict[datetime, Candle] = {}
    cursor = _ms(end)
    while True:
        params: dict[str, str | int] = {
            "instId": symbol,
            "bar": BAR,
            "after": cursor,
            "limit": page_size,
        }
        rows = _data(await http.get("/api/v5/market/history-candles", params=params))
        if not rows:
            break
        # WATCH: confirm "0" là nến đang chạy; lấy nó thì backtest thấy giá chưa chốt.
        page = [_candle(symbol, r) for r in rows if r[COL_CONFIRM] == CLOSED]
        collected.update({c.open_at: c for c in page})
        oldest = min(int(r[0]) for r in rows)
        if datetime.fromtimestamp(oldest / MS_PER_SECOND, tz=UTC) <= start:
            break
        cursor = oldest
    for open_at in sorted(collected):
        if start <= open_at < end:
            yield collected[open_at]


async def download_instrument(http: httpx.AsyncClient, *, symbol: str) -> InstrumentRules:
    """Tick size, quantity step, minimum quantity and max leverage of a SWAP, in coin units.

    OKX sizes orders in contracts; `ctVal` is the coin per contract (BTC 0.01), so the coin rules
    are the contract rules times `ctVal`.
    """
    params = {"instType": "SWAP", "instId": symbol}
    rows = _data(await http.get("/api/v5/public/instruments", params=params))
    if not rows:
        msg = f"no instrument {symbol}"
        raise HistoryError(msg)
    item = rows[0]
    contract_value = Decimal(item["ctVal"])
    return InstrumentRules(
        symbol=symbol,
        tick_size=Decimal(item["tickSz"]),
        qty_step=Decimal(item["lotSz"]) * contract_value,
        min_qty=Decimal(item["minSz"]) * contract_value,
        max_leverage=Decimal(item["lever"]),
    )
