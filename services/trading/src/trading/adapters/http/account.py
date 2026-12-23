"""`GET /v1/account`: the last account snapshot plus the risk state. Never calls the exchange."""

from dataclasses import asdict
from datetime import date, datetime
from decimal import Decimal

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from hub_common.auth import require_scope
from trading.application.queries import AccountView, GetAccount
from trading.domain.journal import plain

READ = Depends(require_scope("trading:read"))


def _text(value: Decimal | None) -> str | None:
    return None if value is None else plain(value)


def _any_text(value: Decimal | int) -> str:
    return plain(value) if isinstance(value, Decimal) else str(value)


class PositionOut(BaseModel):
    symbol: str
    side: str
    size: str
    entry_price: str
    mark_price: str
    stop_loss: str | None
    take_profit: str | None
    unrealized_pnl: str


class RiskOut(BaseModel):
    halted: bool
    halted_at: datetime | None
    day: date
    day_start_equity: str | None
    day_loss_pct: str | None
    trades_today: int
    limits: dict[str, str]


class AccountOut(BaseModel):
    environment: str
    snapshot_at: datetime | None
    equity: str | None
    available: str | None
    positions: list[PositionOut]
    risk: RiskOut


def _out(view: AccountView, environment: str) -> AccountOut:
    snapshot = view.snapshot
    risk = view.risk
    positions = [] if snapshot is None else snapshot.positions
    return AccountOut(
        environment=environment,
        snapshot_at=None if snapshot is None else snapshot.taken_at,
        equity=None if snapshot is None else plain(snapshot.equity),
        available=None if snapshot is None else plain(snapshot.available),
        positions=[
            PositionOut(
                symbol=p.symbol,
                side=p.side.value,
                size=plain(p.size),
                entry_price=plain(p.entry_price),
                mark_price=plain(p.mark_price),
                stop_loss=_text(p.stop_loss),
                take_profit=_text(p.take_profit),
                unrealized_pnl=plain(p.unrealized_pnl),
            )
            for p in positions
        ],
        risk=RiskOut(
            halted=risk.halt.halted,
            halted_at=risk.halt.halted_at,
            day=risk.day,
            day_start_equity=_text(risk.day_start_equity),
            day_loss_pct=_text(risk.day_loss_pct),
            trades_today=risk.trades_today,
            limits={name: _any_text(value) for name, value in asdict(risk.limits).items()},
        ),
    )


def build_account_router(get_account: GetAccount, environment: str) -> APIRouter:
    router = APIRouter(prefix="/v1", tags=["account"], dependencies=[READ])

    @router.get("/account")
    async def account() -> AccountOut:
        return _out(await get_account(), environment)

    return router
