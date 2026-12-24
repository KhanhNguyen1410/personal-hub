"""Ports to the exchange, split by what a caller needs (interface segregation, spec §10.6).

JAVA≈: ba interface nhỏ thay vì một `ExchangeService` to; `typing.Protocol` là structural typing,
adapter không cần `implements`.
"""

import uuid
from collections.abc import Mapping
from datetime import date, datetime
from decimal import Decimal
from typing import Protocol

from trading.application.paging import Keyset, Page
from trading.domain.journal import (
    AccountSnapshot,
    HaltState,
    Trade,
    TradeDetail,
    TradeFields,
    TradeRef,
    TradeStatus,
)
from trading.domain.market import (
    AccountBalance,
    Candle,
    CandleInterval,
    ClosedPnl,
    EntryOrder,
    InstrumentRules,
    PlacedOrder,
    Position,
    Quote,
    Signal,
)
from trading.domain.paper import PaperAccount, PaperClose, PaperPosition
from trading.domain.risk import Rejected, RiskContext


class MarketDataReader(Protocol):
    async def closed_candles(self, symbol: str, *, limit: int) -> list[Candle]:
        """Closed 15m candles, oldest first; the candle still forming is never included."""
        ...

    async def last_price(self, symbol: str) -> Decimal: ...

    async def instrument(self, symbol: str) -> InstrumentRules:
        """Exchange limits in coin units."""
        ...


class CandleReader(Protocol):
    async def candles_since(self, symbol: str, *, since: datetime) -> list[Candle]:
        """Every closed 1m candle with `open_at >= since`, oldest first, without gaps.

        Raises:
            ExchangeUnavailable: a page failed or a minute is missing; nothing is guessed.
        """
        ...

    async def recent_candles(
        self, symbol: str, interval: CandleInterval, *, limit: int
    ) -> list[Candle]:
        """For the chart: newest `limit` candles, oldest first, the forming one included."""
        ...


class MarketFeed(MarketDataReader, CandleReader, Protocol):
    """All public market data: what the paper account prices and settles with."""

    async def quote(self, symbol: str) -> Quote:
        """The last price with the exchange's own time of it."""
        ...


class OrderPlacer(Protocol):
    async def set_leverage(self, symbol: str, leverage: int) -> None:
        """Setting the level it already has is not an error."""
        ...

    async def place_entry(self, order: EntryOrder) -> PlacedOrder:
        """Raises `OrderOutcomeUnknown` when the order may or may not have landed; never resend."""
        ...

    async def close_position(self, symbol: str, client_order_id: str) -> PlacedOrder:
        """Close the whole position at market; the exchange drops its TP/SL with it."""
        ...

    async def find_order(self, symbol: str, client_order_id: str) -> PlacedOrder | None:
        """Look in open and historical orders; `None` means the exchange has no such order."""
        ...

    async def cancel_all(self) -> int:
        """Cancel every order that could open or change a position; returns how many.

        A position's own stop-loss, take-profit and trailing stop stay: they go when the position
        does, and a position nobody managed to close must keep its stop.
        """
        ...


class PositionReader(Protocol):
    async def positions(self) -> list[Position]: ...

    async def held_symbols(self) -> set[str]:
        """Pairs with an open position. Asks for no price, so a dead price source cannot fail it."""
        ...

    async def equity(self) -> AccountBalance: ...

    async def closed_pnl(self, symbol: str, *, since: datetime) -> list[ClosedPnl]: ...


class AccountExchange(PositionReader, OrderPlacer, Protocol):
    """What the sync needs: read the account, look orders up, close a naked position."""


class Exchange(MarketDataReader, OrderPlacer, PositionReader, Protocol):
    """All three; the adapters implement this, use cases ask only for the part they use."""


class PaperStore(Protocol):
    """The paper account's money, orders and positions. Every write is one atomic step.

    Every method raises `ExchangeUnavailable` when the store failed and nothing was written; the
    writes raise `OrderOutcomeUnknown` when it failed while committing.
    """

    async def account(self) -> PaperAccount:
        """Cash and open positions, read together; the first use creates the account."""
        ...

    async def set_leverage(self, symbol: str, leverage: int) -> None: ...

    async def open_position(self, order: EntryOrder, *, fill: Decimal, at: datetime) -> PlacedOrder:
        """Record the entry and its position, or answer the earlier order with the same id.

        Raises:
            ExchangeRejected: `check_entry` refuses it, or the id belongs to another order.
        """
        ...

    async def mark_checked(self, position: PaperPosition, *, until: datetime) -> None:
        """Candles before `until` touched nothing; it never moves back."""
        ...

    async def close(
        self, position: PaperPosition, closing: PaperClose, *, client_order_id: str | None = None
    ) -> bool:
        """Close it and book the PnL into the cash; False, and no change, if it was closed."""
        ...

    async def find_order(self, symbol: str, client_order_id: str) -> PlacedOrder | None: ...

    async def closed_pnl(self, symbol: str, *, since: datetime) -> list[ClosedPnl]:
        """Positions closed at or after `since`, oldest first."""
        ...


class TradeJournal(Protocol):
    """Write side of the journal: the database is the truth of every trade's life."""

    async def open_signal(self, signal: Signal, *, now: datetime) -> uuid.UUID | Rejected:
        """Insert `awaiting_approval`.

        A pair that already has a live trade gets a `rejected_by_risk` row (`position_open`) and
        `Rejected`; the same (symbol, strategy, candle) twice returns the first id.
        """
        ...

    async def record_rejection(
        self, signal: Signal, rejected: Rejected, *, now: datetime
    ) -> uuid.UUID:
        """Keep the signal as `rejected_by_risk`; a row of it still awaiting approval ends so too.

        A row already past that wait (an order may be out) is left alone.
        """
        ...

    async def transition(  # noqa: PLR0913 - the journal's one write; the event rides along
        self,
        trade_id: uuid.UUID,
        to: TradeStatus,
        *,
        event: str,
        detail: Mapping[str, str],
        now: datetime,
        fields: TradeFields | None = None,
    ) -> None:
        """Change status and write the event in one transaction.

        Raises:
            TradeNotFound: no such trade.
            InvalidTransition: the lifecycle table refuses the move.
            TradingHalted: `to` is `placing` and the kill switch is on (checked under a share
                lock on the halt row, so a release cannot unlock around it).
        """
        ...

    async def record_event(
        self, trade_id: uuid.UUID, *, event: str, detail: Mapping[str, str], now: datetime
    ) -> None:
        """Add a journal event that does not change the status (risk, approval, recheck).

        Raises:
            TradeNotFound: no such trade.
        """
        ...

    async def status_of(self, trade_id: uuid.UUID) -> TradeStatus:
        """The current status (the truth when a step's outcome is unknown); `TradeNotFound`."""
        ...

    async def live_trades(self) -> list[TradeRef]: ...

    async def trades_today(self, day: date) -> int:
        """Trades placed on business day `day` (`placing`, `open`, `closed`, `unknown`)."""
        ...


class TradeReader(Protocol):
    """Read side, for the API."""

    async def list_recent(
        self, *, limit: int, status: TradeStatus | None, symbol: str | None, after: Keyset | None
    ) -> Page[Trade]: ...

    async def get(self, trade_id: uuid.UUID) -> TradeDetail:
        """Raises `TradeNotFound`."""
        ...


class RiskContextReader(Protocol):
    """The part of the risk state the trade use cases read (interface segregation)."""

    async def context(
        self, *, equity: Decimal, day: date, open_symbols: frozenset[str]
    ) -> RiskContext:
        """The risk gate's input.

        Fixes the day's start equity if the sync has not (`record_day_start`).
        """
        ...

    async def is_halted(self) -> bool:
        """Whether the kill switch is on; the DB row is the truth (the API writes it first)."""
        ...


class RiskStateStore(RiskContextReader, Protocol):
    async def record_day_start(self, *, day: date, equity: Decimal) -> None:
        """Fix the start equity of business day `day`; a day that has one keeps it."""
        ...

    async def day_start_equity(self, day: date) -> Decimal | None: ...

    async def halt(self, *, by: str, now: datetime) -> HaltState:
        """Turn the kill switch on; already halted returns the existing state (same `halt_id`)."""
        ...

    async def release(self, *, now: datetime) -> None:
        """Unlock, atomically with the checks (Khánh, 22/12/2026).

        Raises:
            NotHalted: the switch is off.
            NoSnapshotAfterHalt: no snapshot taken strictly after the halt.
            PositionsStillOpen: that snapshot has a position.
            TradesStillLive: a trade is in `placing`, `open` or `unknown`.
        """
        ...

    async def is_halted(self) -> bool: ...

    async def halt_state(self) -> HaltState: ...


class SnapshotStore(Protocol):
    async def save(self, snapshot: AccountSnapshot) -> None: ...

    async def latest(self) -> AccountSnapshot | None: ...


class KillSwitchStarter(Protocol):
    async def start(self, halt_id: uuid.UUID) -> str:
        """Start `trading.kill-switch.<halt_id>` and return its workflow id.

        An id that is already running counts as started.

        Raises:
            KillSwitchNotStarted: the workflow engine could not be reached (the adapter translates
                its own transport errors; anything else is a bug and propagates).
        """
        ...

    async def is_running(self, halt_id: uuid.UUID) -> bool:
        """Whether `trading.kill-switch.<halt_id>` is running right now.

        Raises:
            KillSwitchNotStarted: the workflow engine could not be reached.
        """
        ...
