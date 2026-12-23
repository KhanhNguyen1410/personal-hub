"""Candles for the chart: the public feed behind a short cache, for the watched pairs only."""

import asyncio
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Final

from trading.application.ports import CandleReader
from trading.domain.errors import SymbolNotWatched
from trading.domain.market import Candle, CandleInterval

FRESH_SECONDS: Final = 3.0


@dataclass(frozen=True, slots=True, kw_only=True)
class CandleQuery:
    symbol: str
    interval: CandleInterval
    limit: int


@dataclass(frozen=True, slots=True, kw_only=True)
class _Fresh:
    until: float
    candles: list[Candle]


@dataclass(slots=True, kw_only=True)
class GetCandles:
    """Recent candles, oldest first; the last one may still be forming.

    Equal queries within `FRESH_SECONDS` share one answer, and equal queries at the same time share
    one call to the exchange. A failure is never kept.
    """

    market: CandleReader
    symbols: tuple[str, ...]
    clock: Callable[[], float] = time.monotonic
    _fresh: dict[CandleQuery, _Fresh] = field(default_factory=dict, init=False)
    _running: dict[CandleQuery, asyncio.Task[list[Candle]]] = field(
        default_factory=dict, init=False
    )

    async def __call__(self, query: CandleQuery) -> list[Candle]:
        """
        Raises:
            SymbolNotWatched: the pair is not in the settings; nothing is asked of the exchange.
            ExchangeUnavailable: the public feed did not answer.
        """
        if query.symbol not in self.symbols:
            msg = f"{query.symbol} is not one of the watched pairs"
            raise SymbolNotWatched(msg)
        self._forget_expired()
        kept = self._fresh.get(query)
        if kept is not None:
            return kept.candles
        # WATCH: `shield`: người đầu tiên đóng tab thì chỉ request của họ bị huỷ, những người đang
        # chờ chung lần gọi đó vẫn nhận được nến.
        return await asyncio.shield(self._running.get(query) or self._start(query))

    def _start(self, query: CandleQuery) -> asyncio.Task[list[Candle]]:
        task = asyncio.create_task(
            self.market.recent_candles(query.symbol, query.interval, limit=query.limit)
        )
        self._running[query] = task

        def finished(done: asyncio.Task[list[Candle]]) -> None:
            del self._running[query]
            # `exception()` also marks it as seen, for when every caller has gone away.
            if not done.cancelled() and done.exception() is None:
                until = self.clock() + FRESH_SECONDS
                self._fresh[query] = _Fresh(until=until, candles=done.result())

        task.add_done_callback(finished)
        return task

    def _forget_expired(self) -> None:
        # `limit` is part of the key: without this, asking 1000 limits would keep 1000 answers.
        now = self.clock()
        for query in [q for q, kept in self._fresh.items() if kept.until <= now]:
            del self._fresh[query]
