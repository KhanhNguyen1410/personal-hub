"""`PaperExchange`: the `Exchange` port on public prices and an account we keep ourselves.

LEARN: [DIP] use case và workflow chỉ biết port `Exchange`, nên "sàn" có thể là một tài khoản trong
Postgres mà không dòng nào của chúng phải đổi (ADR-019).
"""

import asyncio
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Final

from trading.application.ports import MarketFeed, PaperStore
from trading.domain.errors import NO_POSITION_CODE, ExchangeRejected, ExchangeUnavailable
from trading.domain.market import (
    AccountBalance,
    Candle,
    ClosedPnl,
    EntryOrder,
    InstrumentRules,
    PlacedOrder,
    Position,
    ensure_client_order_id,
)
from trading.domain.paper import (
    PaperExit,
    PaperPosition,
    balance,
    book,
    close_fill,
    entry_fill,
    filled_order,
    to_position,
)
from trading.domain.sizing import RiskLimits

# Reads before an order is written, and the pause between them.
READ_ATTEMPTS: Final = 3
READ_PAUSE_SECONDS: Final = 0.5


@dataclass(frozen=True, slots=True, kw_only=True)
class _Quote:
    price: Decimal
    asked_at: datetime


@dataclass(frozen=True, slots=True, kw_only=True)
class PaperExchange:
    """WATCH: mọi lời gọi mạng lấy giá xảy ra TRƯỚC khi mở transaction; `PaperStore` giữ khoá dòng
    tài khoản nên chờ mạng bên trong nó là chặn sync và kill switch."""

    market: MarketFeed
    store: PaperStore
    limits: RiskLimits
    clock: Callable[[], datetime]
    read_pause_seconds: float = READ_PAUSE_SECONDS

    # --- MarketDataReader: the public feed as it is -------------------------------------------
    async def closed_candles(self, symbol: str, *, limit: int) -> list[Candle]:
        return await self.market.closed_candles(symbol, limit=limit)

    async def last_price(self, symbol: str) -> Decimal:
        return await self.market.last_price(symbol)

    async def instrument(self, symbol: str) -> InstrumentRules:
        return await self.market.instrument(symbol)

    # --- OrderPlacer --------------------------------------------------------------------------
    async def set_leverage(self, symbol: str, leverage: int) -> None:
        await self.store.set_leverage(symbol, leverage)

    async def place_entry(self, order: EntryOrder) -> PlacedOrder:
        ensure_client_order_id(order.client_order_id)
        quote = await self._patiently(lambda: self._quote(order.symbol))
        fill = entry_fill(order.side, quote.price, self.limits.slippage)
        return await self.store.open_position(order, fill=fill, at=quote.asked_at)

    async def close_position(self, symbol: str, client_order_id: str) -> PlacedOrder:
        ensure_client_order_id(client_order_id)
        position = await self._patiently(lambda: self._held(symbol))
        if position is None:
            raise _no_position(symbol)
        quote = await self._patiently(lambda: self._quote(symbol))
        price = close_fill(position.side, quote.price, self.limits.slippage)
        exit_ = PaperExit(price=price, reason="manual", at=quote.asked_at)
        closing = book(position, exit_, self.limits.taker_fee)
        if not await self.store.close(position, closing, client_order_id=client_order_id):
            raise _no_position(symbol)  # someone else closed it while we asked for the price
        return filled_order(client_order_id, position.qty, exit_.price)

    async def find_order(self, symbol: str, client_order_id: str) -> PlacedOrder | None:
        return await self.store.find_order(symbol, client_order_id)

    async def cancel_all(self) -> int:
        """Market orders fill at once, so nothing ever waits in the book."""
        return 0

    # --- PositionReader -----------------------------------------------------------------------
    async def positions(self) -> list[Position]:
        account = await self.store.account()
        prices = await self._prices(p.symbol for p in account.positions)
        return [to_position(p, prices[p.symbol]) for p in account.positions]

    async def equity(self) -> AccountBalance:
        account = await self.store.account()
        return balance(account, await self._prices(p.symbol for p in account.positions))

    async def closed_pnl(self, symbol: str, *, since: datetime) -> list[ClosedPnl]:
        return await self.store.closed_pnl(symbol, since=since)

    # --- internals ----------------------------------------------------------------------------
    async def _held(self, symbol: str) -> PaperPosition | None:
        account = await self.store.account()
        return next((p for p in account.positions if p.symbol == symbol), None)

    async def _quote(self, symbol: str) -> _Quote:
        # WATCH: lấy giờ TRƯỚC khi hỏi giá. Hỏi giá lúc 12:00:59 mà ghi giờ 12:01 thì cả nến 12:01
        # bị coi là "phút vào lệnh" và không bao giờ được xét SL.
        asked_at = self.clock()
        return _Quote(price=await self.market.last_price(symbol), asked_at=asked_at)

    async def _patiently[T](self, read: Callable[[], Awaitable[T]]) -> T:
        """`read`, tried a few times: nothing has been written yet, so asking again is safe."""
        # WATCH: đặt và đóng lệnh chạy dưới NO_RETRY. Một lần đọc giá lỗi mà ném ra thì workflow đi
        # tra một lệnh không hề tồn tại suốt 2 phút rồi để trade ở `unknown`.
        for _ in range(READ_ATTEMPTS - 1):
            try:
                return await read()
            except ExchangeUnavailable:
                await asyncio.sleep(self.read_pause_seconds)
        return await read()

    async def _prices(self, symbols: Iterable[str]) -> dict[str, Decimal]:
        return {symbol: await self.market.last_price(symbol) for symbol in symbols}


def _no_position(symbol: str) -> ExchangeRejected:
    return ExchangeRejected(f"no position on {symbol}", code=NO_POSITION_CODE)
