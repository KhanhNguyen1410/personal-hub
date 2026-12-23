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

from trading.application.ports import MarketDataReader, MarketFeed, PaperStore
from trading.domain.errors import (
    NO_POSITION_CODE,
    ExchangeError,
    ExchangeRejected,
    ExchangeUnavailable,
    OrderOutcomeUnknown,
)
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
    MINUTE,
    PaperExit,
    PaperPosition,
    balance,
    book,
    close_fill,
    entry_fill,
    filled_order,
    find_exit,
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
        await self._patiently(self.settle_due)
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

    # --- the stop and the target --------------------------------------------------------------
    async def settle_due(self) -> None:
        """Close every position whose stop or target a closed minute has touched.

        Called before anything reads or changes the account, so nobody sees a position that is
        already gone. A pair that fails does not keep the others from being settled.

        Raises:
            ExchangeUnavailable: a pair's candles could not be read in full; that pair is as it was.
        """
        failure: ExchangeError | None = None
        for position in (await self.store.account()).positions:
            try:
                await self._settle(position)
            except ExchangeError as err:
                failure = failure or err
        if failure is not None:
            raise failure

    async def _settle(self, position: PaperPosition) -> None:
        candles = await self.market.candles_since(position.symbol, since=position.checked_until)
        if not candles:
            return
        exit_ = find_exit(position, candles)
        try:
            if exit_ is None:
                await self.store.mark_checked(position, until=candles[-1].open_at + MINUTE)
            else:
                # False: another process settled or closed it first, and booked it.
                await self.store.close(position, book(position, exit_, self.limits.taker_fee))
        except OrderOutcomeUnknown as err:
            # Not an order: the next scan finds the same candle, or finds the position closed.
            raise ExchangeUnavailable(err.message) from err

    # --- PositionReader -----------------------------------------------------------------------
    async def positions(self) -> list[Position]:
        await self.settle_due()
        account = await self.store.account()
        prices = await self._prices(p.symbol for p in account.positions)
        return [to_position(p, prices[p.symbol]) for p in account.positions]

    async def equity(self) -> AccountBalance:
        await self.settle_due()
        account = await self.store.account()
        return balance(account, await self._prices(p.symbol for p in account.positions))

    async def closed_pnl(self, symbol: str, *, since: datetime) -> list[ClosedPnl]:
        return await self.store.closed_pnl(symbol, since=since)

    # --- internals ----------------------------------------------------------------------------
    async def _held(self, symbol: str) -> PaperPosition | None:
        """The pair's position, once settled."""
        found = await self._position_of(symbol)
        if found is None:
            return None
        # WATCH: chỉ thanh toán ĐÚNG cặp này: cặp khác mất nguồn giá không được chặn kill switch.
        await self._settle(found)
        return await self._position_of(symbol)

    async def _position_of(self, symbol: str) -> PaperPosition | None:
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


async def check_prices(market: MarketDataReader, symbols: Iterable[str]) -> None:
    """Read one price per pair, so that a worker without a price source does not start.

    Raises:
        ExchangeUnavailable: a pair has no price.
    """
    for symbol in symbols:
        await market.last_price(symbol)


def _no_position(symbol: str) -> ExchangeRejected:
    return ExchangeRejected(f"no position on {symbol}", code=NO_POSITION_CODE)
