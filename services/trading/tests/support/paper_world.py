"""A paper account on Postgres with hand-made minutes and a clock the test moves."""

from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Final

from builders import limits
from fake_exchange import FakeExchange
from fake_starter import FakeKillSwitchStarter
from sqlalchemy.ext.asyncio import AsyncEngine

from trading.adapters.db.paper import SqlPaperStore
from trading.adapters.db.risk_state import SqlRiskStateStore
from trading.adapters.db.snapshots import SqlSnapshotStore
from trading.adapters.db.trades import SqlTradeJournal
from trading.application.paper import PaperExchange
from trading.application.sync import SyncAccount
from trading.domain.market import Candle, EntryOrder, Side

BTC: Final = "BTCUSDT"
ETH: Final = "ETHUSDT"
MINUTE: Final = timedelta(minutes=1)
OPENED: Final = datetime(2026, 12, 23, 12, 0, 30, tzinfo=UTC)
EQUITY: Final = Decimal(10000)
FEE: Final = Decimal("0.0005")
PRICE: Final = Decimal(100)
# Entries at 100: long 90/120, short 110/80. No slippage, so the fill is exactly 100.
LONG: Final = EntryOrder(
    symbol=BTC,
    side=Side.BUY,
    qty=Decimal(2),
    stop_loss=Decimal(90),
    take_profit=Decimal(120),
    client_order_id="hublong1",
)
SHORT: Final = replace(
    LONG,
    symbol=ETH,
    side=Side.SELL,
    stop_loss=Decimal(110),
    take_profit=Decimal(80),
    client_order_id="hubshort1",
)
LONG_STOP_PNL: Final = Decimal(-20) - (100 + 90) * 2 * FEE
LONG_TARGET_PNL: Final = Decimal(40) - (100 + 120) * 2 * FEE
SHORT_STOP_PNL: Final = Decimal(-20) - (100 + 110) * 2 * FEE
SHORT_TARGET_PNL: Final = Decimal(40) - (100 + 80) * 2 * FEE


def minute_after(index: int, start: datetime = OPENED) -> datetime:
    return start.replace(second=0, microsecond=0) + index * MINUTE


@dataclass(slots=True)
class PaperWorld:
    engine: AsyncEngine
    now: datetime = OPENED
    market: FakeExchange = field(init=False)

    def __post_init__(self) -> None:
        self.market = FakeExchange(clock=lambda: self.now, prices={BTC: PRICE, ETH: PRICE})

    def exchange(self) -> PaperExchange:
        """Another process on the same account."""
        return PaperExchange(
            market=self.market,
            store=SqlPaperStore(self.engine, starting_equity=EQUITY),
            limits=limits(taker_fee=FEE, slippage="0"),
            clock=lambda: self.now,
            read_pause_seconds=0,
        )

    def sync(self) -> SyncAccount:
        return SyncAccount(
            exchange=self.exchange(),
            journal=SqlTradeJournal(self.engine),
            snapshots=SqlSnapshotStore(self.engine),
            risk_state=SqlRiskStateStore(self.engine),
            starter=FakeKillSwitchStarter(),
            clock=lambda: self.now,
            approval_orphan_after=timedelta(hours=1),
        )

    def minutes(
        self, symbol: str, count: int, *, touch: tuple[int, str] | None = None, start: int = 0
    ) -> None:
        """`count` flat minutes at 100 from the entry minute on, and move the clock past them.

        `touch`: at minute `index` the price reaches `price` and comes back.
        """
        candles = [self._minute(symbol, i) for i in range(start, start + count)]
        if touch is not None:
            at, price = touch[0] - start, Decimal(touch[1])
            flat = candles[at]
            candles[at] = replace(flat, high=max(PRICE, price), low=min(PRICE, price))
        self.market.seed_minutes(symbol, candles)
        self.now = max(self.now, minute_after(start + count) + timedelta(seconds=5))

    @staticmethod
    def _minute(symbol: str, index: int) -> Candle:
        return Candle(
            symbol=symbol,
            open_at=minute_after(index),
            open=PRICE,
            high=PRICE,
            low=PRICE,
            close=PRICE,
            volume=Decimal(1),
        )
