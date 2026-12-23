"""`/v1/trades`: the journal, read only. Thin: parse, call the reader, shape the reply."""

import uuid
from datetime import datetime
from decimal import Decimal

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from hub_common.auth import require_scope
from trading.adapters.http.paging import (
    DEFAULT_LIMIT,
    LimitQuery,
    decode_cursor,
    encode_cursor,
)
from trading.application.ports import TradeReader
from trading.domain.journal import Trade, TradeDetail, TradeStatus, plain

READ = Depends(require_scope("trading:read"))


def _text(value: Decimal | None) -> str | None:
    return None if value is None else plain(value)


class TradeEventOut(BaseModel):
    at: datetime
    kind: str
    detail: dict[str, object]


class TradeOut(BaseModel):
    id: uuid.UUID
    symbol: str
    side: str
    strategy: str
    status: str
    candle_open_at: datetime
    entry_price: str | None
    stop_loss: str | None
    take_profit: str | None
    qty: str | None
    leverage: int | None
    client_order_id: str | None
    exchange_order_id: str | None
    approval_id: uuid.UUID | None
    reject_reason: str | None
    realized_pnl: str | None
    fees: str | None
    opened_at: datetime | None
    closed_at: datetime | None
    created_at: datetime


class TradeDetailOut(TradeOut):
    events: list[TradeEventOut]


class TradePage(BaseModel):
    items: list[TradeOut]
    next_cursor: str | None


def _fields(trade: Trade) -> dict[str, object]:
    return {
        "id": trade.id,
        "symbol": trade.symbol,
        "side": trade.side.value,
        "strategy": trade.strategy,
        "status": trade.status.value,
        "candle_open_at": trade.candle_open_at,
        "entry_price": _text(trade.entry_price),
        "stop_loss": _text(trade.stop_loss),
        "take_profit": _text(trade.take_profit),
        "qty": _text(trade.qty),
        "leverage": trade.leverage,
        "client_order_id": trade.client_order_id,
        "exchange_order_id": trade.exchange_order_id,
        "approval_id": trade.approval_id,
        "reject_reason": trade.reject_reason,
        "realized_pnl": _text(trade.realized_pnl),
        "fees": _text(trade.fees),
        "opened_at": trade.opened_at,
        "closed_at": trade.closed_at,
        "created_at": trade.created_at,
    }


def _detail(detail: TradeDetail) -> TradeDetailOut:
    events = [TradeEventOut(at=e.at, kind=e.kind, detail=dict(e.detail)) for e in detail.events]
    return TradeDetailOut(**_fields(detail.trade), events=events)


def build_trades_router(trades: TradeReader) -> APIRouter:
    router = APIRouter(prefix="/v1/trades", tags=["trades"], dependencies=[READ])

    @router.get("")
    async def list_trades(
        status: TradeStatus | None = None,
        symbol: str | None = None,
        limit: LimitQuery = DEFAULT_LIMIT,
        cursor: str | None = None,
    ) -> TradePage:
        after = decode_cursor(cursor) if cursor else None
        page = await trades.list_recent(limit=limit, status=status, symbol=symbol, after=after)
        return TradePage(
            items=[TradeOut(**_fields(t)) for t in page.items],
            next_cursor=encode_cursor(page.next) if page.next else None,
        )

    @router.get("/{trade_id}")
    async def get_trade(trade_id: uuid.UUID) -> TradeDetailOut:
        return _detail(await trades.get(trade_id))

    return router
