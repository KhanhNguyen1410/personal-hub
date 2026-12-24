"""`GET /v1/candles`: public prices for the chart. The only route that reaches the exchange."""

from datetime import datetime
from typing import Annotated, Final

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from hub_common.auth import require_scope
from trading.application.candles import CandleQuery, GetCandles
from trading.domain.journal import plain
from trading.domain.market import Candle, CandleInterval

READ = Depends(require_scope("trading:read"))
DEFAULT_LIMIT: Final = 300
MAX_LIMIT: Final = 1000


class CandleOut(BaseModel):
    open_at: datetime
    open: str
    high: str
    low: str
    close: str
    volume: str


class CandlesOut(BaseModel):
    symbol: str
    interval: CandleInterval
    candles: list[CandleOut]


def _out(candle: Candle) -> CandleOut:
    return CandleOut(
        open_at=candle.open_at,
        open=plain(candle.open),
        high=plain(candle.high),
        low=plain(candle.low),
        close=plain(candle.close),
        volume=plain(candle.volume),
    )


def build_candles_router(get_candles: GetCandles) -> APIRouter:
    router = APIRouter(prefix="/v1", tags=["candles"], dependencies=[READ])

    @router.get("/candles")
    async def candles(
        symbol: str,
        interval: CandleInterval,
        limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = DEFAULT_LIMIT,
    ) -> CandlesOut:
        found = await get_candles(CandleQuery(symbol=symbol, interval=interval, limit=limit))
        return CandlesOut(symbol=symbol, interval=interval, candles=[_out(c) for c in found])

    return router
