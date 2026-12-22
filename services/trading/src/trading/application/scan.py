"""Scan: run every strategy on every symbol's closed candles (plan-p4 Task 8)."""

from collections.abc import Mapping
from dataclasses import dataclass

from trading.application.ports import MarketDataReader
from trading.domain.market import Signal
from trading.domain.strategies import Strategy


@dataclass(frozen=True, slots=True, kw_only=True)
class ScanMarket:
    market: MarketDataReader
    symbols: tuple[str, ...]
    strategies: Mapping[str, Strategy]

    async def __call__(self) -> list[Signal]:
        """The signals of the last closed candle, one per firing (symbol, strategy)."""
        if not self.strategies:
            return []
        # LEARN: đọc một lần đủ nến cho chiến lược cần nhiều nhất; mỗi chiến lược tự cắt.
        limit = max(s.required_candles for s in self.strategies.values())
        signals: list[Signal] = []
        for symbol in self.symbols:
            # WATCH: `closed_candles` không bao giờ trả nến đang chạy; tín hiệu trên nến chưa đóng
            # sẽ đổi khi nến đóng.
            candles = await self.market.closed_candles(symbol, limit=limit)
            for strategy in self.strategies.values():
                signal = strategy.evaluate(candles)
                if signal is not None:
                    signals.append(signal)
        return signals
