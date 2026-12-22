"""Read use cases for the API."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from hub_common.temporal.time import business_date
from trading.application.ports import RiskStateStore, SnapshotStore, TradeJournal
from trading.domain.journal import AccountSnapshot, HaltState
from trading.domain.risk import RiskLimits

Clock = Callable[[], datetime]


@dataclass(frozen=True, slots=True, kw_only=True)
class RiskView:
    halt: HaltState
    day: date
    day_start_equity: Decimal | None
    day_loss_pct: Decimal | None
    trades_today: int
    limits: RiskLimits


@dataclass(frozen=True, slots=True, kw_only=True)
class AccountView:
    snapshot: AccountSnapshot | None
    risk: RiskView


@dataclass(frozen=True, slots=True, kw_only=True)
class GetAccount:
    snapshots: SnapshotStore
    risk_state: RiskStateStore
    journal: TradeJournal
    limits: RiskLimits
    clock: Clock

    async def __call__(self) -> AccountView:
        day = business_date(self.clock())
        snapshot = await self.snapshots.latest()
        start = await self.risk_state.day_start_equity(day)
        loss = None
        if snapshot is not None and start:
            # Positive means a loss, like the risk gate's own `day_start - equity`.
            loss = (start - snapshot.equity) / start
        risk = RiskView(
            halt=await self.risk_state.halt_state(),
            day=day,
            day_start_equity=start,
            day_loss_pct=loss,
            trades_today=await self.journal.trades_today(day),
            limits=self.limits,
        )
        return AccountView(snapshot=snapshot, risk=risk)
