"""`TradeJournal` and `TradeReader` on Postgres."""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from dataclasses import fields as dataclass_fields
from datetime import date, datetime
from typing import Any

from sqlalchemy import Date, RowMapping, cast, func, insert, select, tuple_, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from hub_common.temporal.time import BUSINESS_TZ
from trading.adapters.db.tables import SINGLETON_ID, halt_state, trade_events, trades
from trading.application.paging import Keyset, Page, to_page
from trading.domain.errors import InvalidTransition, TradeNotFound, TradingHalted
from trading.domain.journal import (
    COUNTED_STATUSES,
    LIVE_STATUSES,
    Trade,
    TradeDetail,
    TradeEvent,
    TradeFields,
    TradeRef,
    TradeStatus,
    can_transition,
)
from trading.domain.market import Side, Signal
from trading.domain.risk import Rejected, RejectReason

LIVE_INDEX = "uq_trades_live_symbol"
SIGNAL_CONSTRAINT = "uq_trades_signal"


@dataclass(frozen=True, slots=True)
class _Initial:
    """How a new row starts: awaiting approval, or already rejected with a reason."""

    status: TradeStatus
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class _Stored:
    """The row an insert ended up with: its own, or the older one it collided with."""

    id: uuid.UUID
    status: TradeStatus
    reason: str | None


def _is_live_conflict(error: IntegrityError) -> bool:
    # WATCH: asyncpg báo tên constraint trong thông điệp; phân biệt với vi phạm khác (vd.
    # client_order_id trùng) để không nuốt nhầm lỗi thật thành "position_open".
    cause = getattr(error.orig, "__cause__", None)
    return getattr(cause, "constraint_name", None) == LIVE_INDEX


def _to_trade(row: RowMapping) -> Trade:
    return Trade(
        id=row["id"],
        symbol=row["symbol"],
        side=Side(row["side"]),
        strategy=row["strategy"],
        status=TradeStatus(row["status"]),
        candle_open_at=row["candle_open_at"],
        entry_price=row["entry_price"],
        stop_loss=row["stop_loss"],
        take_profit=row["take_profit"],
        qty=row["qty"],
        leverage=row["leverage"],
        client_order_id=row["client_order_id"],
        exchange_order_id=row["exchange_order_id"],
        approval_id=row["approval_id"],
        reject_reason=row["reject_reason"],
        realized_pnl=row["realized_pnl"],
        fees=row["fees"],
        opened_at=row["opened_at"],
        closed_at=row["closed_at"],
        created_at=row["created_at"],
    )


def _field_values(fields: TradeFields | None) -> dict[str, Any]:
    if fields is None:
        return {}
    values = {f.name: getattr(fields, f.name) for f in dataclass_fields(fields)}
    return {name: value for name, value in values.items() if value is not None}


def business_day_of(moment: Any) -> Any:
    """SQL expression: the business-day date of a timestamp column (UTC+7, not the UTC date)."""
    return cast(func.timezone(BUSINESS_TZ.key, moment), Date)


async def count_trades_on(conn: AsyncConnection, day: date) -> int:
    """Trades whose order was sent on business day `day`; `opened_at` is stamped at `placing`."""
    placed_at = func.coalesce(trades.c.opened_at, trades.c.created_at)
    statement = select(func.count()).where(
        trades.c.status.in_([s.value for s in COUNTED_STATUSES]), business_day_of(placed_at) == day
    )
    return int(await conn.scalar(statement) or 0)


async def _add_event(conn: AsyncConnection, trade_id: uuid.UUID, event: TradeEvent) -> None:
    await conn.execute(
        insert(trade_events).values(
            trade_id=trade_id, at=event.at, kind=event.kind, detail=dict(event.detail)
        )
    )


class SqlTradeJournal:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def open_signal(self, signal: Signal, *, now: datetime) -> uuid.UUID | Rejected:
        # WATCH: cùng một tín hiệu ghi hai lần cùng lúc cũng có thể vấp index của cặp tiền, vì
        # ON CONFLICT chỉ bỏ qua `uq_trades_signal`. Tin ngay là "đã có lệnh khác" thì sẽ từ chối
        # chính lệnh vừa ghi. Postgres chỉ báo lỗi khi bên thắng đã commit, nên ghi lại một lần là
        # thấy dòng của nó; vẫn vấp thì đúng là lệnh khác.
        stored = await self._open(signal, now) or await self._open(signal, now)
        if stored is None:
            rejected = Rejected(
                reason=RejectReason.POSITION_OPEN,
                detail=f"{signal.symbol} already has a live trade",
            )
            await self.record_rejection(signal, rejected, now=now)
            return rejected
        # WATCH: id cũ chỉ trả lại khi dòng đó là lệnh thật. Activity chạy lại sau khi đã thua
        # race thì gặp dòng `rejected_by_risk` cùng khoá: phải nhận lại đúng `Rejected`,
        # không thì Task 7 xin duyệt cho một lệnh đã bị từ chối.
        if stored.status is TradeStatus.REJECTED_BY_RISK:
            reason = RejectReason(stored.reason or RejectReason.POSITION_OPEN)
            return Rejected(reason=reason, detail=f"{signal.symbol} already rejected")
        return stored.id

    async def _open(self, signal: Signal, now: datetime) -> _Stored | None:
        """Write the signal as a live trade, or return None when the pair already has one."""
        # LEARN: mỗi lần thử là một giao dịch riêng; lỗi constraint làm hỏng cả giao dịch đang mở.
        try:
            async with self._engine.begin() as conn:
                initial = _Initial(TradeStatus.AWAITING_APPROVAL)
                return await self._insert(conn, signal, initial, now)
        except IntegrityError as err:
            if not _is_live_conflict(err):
                raise
            return None

    async def record_rejection(
        self, signal: Signal, rejected: Rejected, *, now: datetime
    ) -> uuid.UUID:
        async with self._engine.begin() as conn:
            initial = _Initial(TradeStatus.REJECTED_BY_RISK, rejected.reason.value)
            stored = await self._insert(conn, signal, initial, now)
            trade_id = stored.id
            if stored.status is TradeStatus.AWAITING_APPROVAL:
                await self._reject_waiting(conn, trade_id, rejected, now)
            risk = {"reason": rejected.reason.value, "detail": rejected.detail}
            await _add_event(conn, trade_id, TradeEvent(at=now, kind="risk", detail=risk))
        return trade_id

    @staticmethod
    async def _reject_waiting(
        conn: AsyncConnection, trade_id: uuid.UUID, rejected: Rejected, now: datetime
    ) -> None:
        """End the row an earlier attempt of the same signal left waiting for an approval."""
        # WATCH: `prepare_trade` chạy lại sau khi `open_signal` đã commit mà lần này bị risk gate
        # chặn: để nguyên dòng cũ thì nó giữ chỗ của cặp tiền hơn 3 giờ. Điều kiện `status` trong
        # WHERE: lệnh đã đi tiếp (placing trở đi) thì không đụng tới.
        await conn.execute(
            update(trades)
            .where(
                trades.c.id == trade_id,
                trades.c.status == TradeStatus.AWAITING_APPROVAL.value,
            )
            .values(
                status=TradeStatus.REJECTED_BY_RISK.value,
                reject_reason=rejected.reason.value,
                version=trades.c.version + 1,
                updated_at=now,
            )
        )

    @staticmethod
    async def _insert(
        conn: AsyncConnection, signal: Signal, initial: _Initial, now: datetime
    ) -> _Stored:
        # JAVA≈: INSERT ... ON CONFLICT DO NOTHING thay cho "select rồi insert" của JPA, vốn có
        # khe hở race giữa hai bước.
        statement = (
            pg_insert(trades)
            .values(
                id=uuid.uuid4(),
                symbol=signal.symbol,
                side=signal.side.value,
                strategy=signal.strategy,
                status=initial.status.value,
                candle_open_at=signal.candle_open_at,
                entry_price=signal.entry,
                stop_loss=signal.stop_loss,
                take_profit=signal.take_profit,
                reject_reason=initial.reason,
                created_at=now,
                updated_at=now,
            )
            .on_conflict_do_nothing(constraint=SIGNAL_CONSTRAINT)
            .returning(trades.c.id)
        )
        created = await conn.scalar(statement)
        if created is None:
            existing = select(trades.c.id, trades.c.status, trades.c.reject_reason).where(
                trades.c.symbol == signal.symbol,
                trades.c.strategy == signal.strategy,
                trades.c.candle_open_at == signal.candle_open_at,
            )
            row = (await conn.execute(existing)).one()
            return _Stored(row.id, TradeStatus(row.status), row.reject_reason)
        levels = {
            "side": signal.side.value,
            "entry": str(signal.entry),
            "stop_loss": str(signal.stop_loss),
            "take_profit": str(signal.take_profit),
        }
        await _add_event(conn, created, TradeEvent(at=now, kind="signal", detail=levels))
        return _Stored(created, initial.status, initial.reason)

    async def transition(  # noqa: PLR0913 - mirrors the port
        self,
        trade_id: uuid.UUID,
        to: TradeStatus,
        *,
        event: str,
        detail: Mapping[str, str],
        now: datetime,
        fields: TradeFields | None = None,
    ) -> None:
        async with self._engine.begin() as conn:
            if to is TradeStatus.PLACING:
                # WATCH: khoá `halt_state` (FOR SHARE) TRƯỚC khoá dòng lệnh: thứ tự chung của mọi
                # đường là halt_state rồi mới tới trades/snapshot: không có vòng chờ. Release giữ
                # FOR UPDATE trên dòng này, nên lệnh đang chuyển sang placing hoặc đợi release xong
                # (rồi thấy halted thật), hoặc commit trước và release thấy nó trong bảng đếm lệnh.
                halted = await conn.scalar(
                    select(halt_state.c.halted)
                    .where(halt_state.c.id == SINGLETON_ID)
                    .with_for_update(read=True)
                )
                if halted:
                    message = f"trade {trade_id} cannot be placed while the kill switch is on"
                    raise TradingHalted(message)
            # WATCH: FOR UPDATE khoá dòng cho tới hết giao dịch, nên hai chuyển trạng thái đồng
            # thời của một lệnh (workflow và sync) xếp hàng thay vì ghi đè nhau.
            current = await conn.scalar(
                select(trades.c.status).where(trades.c.id == trade_id).with_for_update()
            )
            if current is None:
                raise TradeNotFound(str(trade_id))
            if not can_transition(TradeStatus(current), to):
                message = f"{current} -> {to.value}"
                raise InvalidTransition(message)
            values = _field_values(fields)
            if to is TradeStatus.PLACING:
                values.setdefault("opened_at", now)
            await conn.execute(
                update(trades)
                .where(trades.c.id == trade_id)
                .values(status=to.value, version=trades.c.version + 1, updated_at=now, **values)
            )
            await _add_event(conn, trade_id, TradeEvent(at=now, kind=event, detail=detail))

    async def record_event(
        self, trade_id: uuid.UUID, *, event: str, detail: Mapping[str, str], now: datetime
    ) -> None:
        async with self._engine.begin() as conn:
            found = await conn.scalar(select(trades.c.id).where(trades.c.id == trade_id))
            if found is None:
                raise TradeNotFound(str(trade_id))
            await _add_event(conn, trade_id, TradeEvent(at=now, kind=event, detail=detail))

    async def status_of(self, trade_id: uuid.UUID) -> TradeStatus:
        async with self._engine.connect() as conn:
            status = await conn.scalar(select(trades.c.status).where(trades.c.id == trade_id))
        if status is None:
            raise TradeNotFound(str(trade_id))
        return TradeStatus(status)

    async def live_trades(self) -> list[TradeRef]:
        statement = (
            select(trades)
            .where(trades.c.status.in_([s.value for s in LIVE_STATUSES]))
            .order_by(trades.c.created_at, trades.c.id)
        )
        async with self._engine.connect() as conn:
            rows = (await conn.execute(statement)).mappings().all()
        return [
            TradeRef(
                id=row["id"],
                symbol=row["symbol"],
                side=Side(row["side"]),
                status=TradeStatus(row["status"]),
                client_order_id=row["client_order_id"],
                exchange_order_id=row["exchange_order_id"],
                opened_at=row["opened_at"],
                stop_loss=row["stop_loss"],
                qty=row["qty"],
                created_at=row["created_at"],
            )
            for row in rows
        ]

    async def trades_today(self, day: date) -> int:
        async with self._engine.connect() as conn:
            return await count_trades_on(conn, day)


class SqlTradeReader:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def list_recent(
        self, *, limit: int, status: TradeStatus | None, symbol: str | None, after: Keyset | None
    ) -> Page[Trade]:
        statement = select(trades)
        if status is not None:
            statement = statement.where(trades.c.status == status.value)
        if symbol is not None:
            statement = statement.where(trades.c.symbol == symbol)
        if after is not None:
            statement = statement.where(
                tuple_(trades.c.created_at, trades.c.id) < tuple_(after.created_at, after.id)
            )
        statement = statement.order_by(trades.c.created_at.desc(), trades.c.id.desc()).limit(
            limit + 1
        )
        async with self._engine.connect() as conn:
            rows = (await conn.execute(statement)).mappings().all()
        return to_page(
            [_to_trade(row) for row in rows],
            limit=limit,
            keyset=lambda t: Keyset(created_at=t.created_at, id=t.id),
        )

    async def get(self, trade_id: uuid.UUID) -> TradeDetail:
        async with self._engine.connect() as conn:
            row = (
                (await conn.execute(select(trades).where(trades.c.id == trade_id)))
                .mappings()
                .first()
            )
            if row is None:
                raise TradeNotFound(str(trade_id))
            events = (
                (
                    await conn.execute(
                        select(trade_events)
                        .where(trade_events.c.trade_id == trade_id)
                        .order_by(trade_events.c.id)
                    )
                )
                .mappings()
                .all()
            )
        return TradeDetail(
            trade=_to_trade(row),
            events=tuple(
                TradeEvent(at=e["at"], kind=e["kind"], detail=e["detail"]) for e in events
            ),
        )
