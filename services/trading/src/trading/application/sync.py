"""Sync (every minute): snapshot the account, book what the exchange closed, sweep orphans.

LEARN: sync là người đối soát cuối cùng giữa sàn và nhật ký. Nó KHÔNG BAO GIỜ gửi lệnh vào; chỉ
đóng vị thế thiếu SL (cùng quy tắc `x...` của TradeWorkflow) và ghi lại sự thật đã có trên sàn.
"""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Final, Literal, Protocol

import structlog

from trading.application.ports import (
    AccountExchange,
    KillSwitchStarter,
    SnapshotStore,
    TradeJournal,
)
from trading.domain.errors import (
    NO_POSITION_CODE,
    ExchangeError,
    ExchangeRejected,
    InvalidTransition,
    KillSwitchNotStarted,
)
from trading.domain.journal import AccountSnapshot, HaltState, TradeFields, TradeRef, TradeStatus
from trading.domain.market import PlacedOrder, Position
from trading.domain.trade import close_client_order_id, order_landed

log = structlog.get_logger()

Severity = Literal["info", "warning", "critical"]

# WATCH: một lệnh `placing` có TradeWorkflow đang chạy là việc của workflow đó (người ghi duy nhất).
# `placing` kéo dài: place (60 s) + tra cứu (2 phút) + verify SL (HTTP_CALL 5 lần) + đóng khẩn cấp
# (60 s) + tra cứu lệnh đóng (2 phút) + ghi nhật ký ≈ 9 phút (theo hằng số). Ngưỡng 15 phút
# (≥ 1,5 lần); sync chỉ động vào lệnh cũ hơn
# ngưỡng này; test `test_orphan_threshold_outlasts_the_whole_placing_phase...` giữ nó đủ lớn.
# Giới hạn: tính theo đồng hồ treo tường; worker chết > 15 phút rồi dậy thì workflow và sync cùng
# ghi. Vẫn an toàn: chuyển trạng thái có kiểm tra, `RecordOutcome` coi "đã ở đích" là no-op.
PLACING_ORPHAN_AFTER: Final = timedelta(minutes=15)
# `unknown` được nhắc lại mỗi giờ (phút 0 của đồng hồ sync), không phải mỗi phút.
UNKNOWN_REMINDER_MINUTE: Final = 0
STOP_MISSING: Final = "stop_loss_missing"
APPROVAL_ABANDONED: Final = "approval_abandoned"
ORDER_NOT_FOUND: Final = "order_not_found"


class HaltReader(Protocol):
    async def halt_state(self) -> HaltState: ...


@dataclass(frozen=True, slots=True, kw_only=True)
class SyncNote:
    title: str
    severity: Severity


@dataclass(frozen=True, slots=True, kw_only=True)
class SyncReport:
    closed: int
    notes: tuple[SyncNote, ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class SyncAccount:
    exchange: AccountExchange
    journal: TradeJournal
    snapshots: SnapshotStore
    risk_state: HaltReader
    starter: KillSwitchStarter
    clock: Callable[[], datetime]
    # WATCH: lâu hơn MỌI thời gian một TradeWorkflow còn sống có thể giữ `awaiting_approval`
    # (bootstrap tính từ TTL duyệt + ngân sách outage của core). Chỉ dòng mà không workflow nào còn
    # ghi mới bị dọn; dọn nhầm cũng an toàn: `placing` từ `cancelled_stale` bị từ chối, không gửi
    # gì.
    approval_orphan_after: timedelta

    async def __call__(self) -> SyncReport:
        # WATCH: đóng dấu giờ TRƯỚC khi đọc sàn. Release tin `taken_at > halted_at` nghĩa là "sàn
        # được đọc sau lúc halt"; dấu giờ lấy sau khi đọc có thể gắn giờ mới lên ảnh cũ.
        now = self.clock()
        positions = await self.exchange.positions()
        balance = await self.exchange.equity()
        await self.snapshots.save(
            AccountSnapshot(
                taken_at=now,
                equity=balance.equity,
                available=balance.available,
                positions=tuple(positions),
            )
        )
        notes: list[SyncNote] = []
        closed = 0
        for trade in await self.journal.live_trades():
            note, did_close = await self._one(trade, positions, now)
            closed += did_close
            if note is not None:
                notes.append(note)
        notes.extend(await self._halted_with_positions(positions))
        return SyncReport(closed=closed, notes=tuple(notes))

    async def _one(
        self, trade: TradeRef, positions: list[Position], now: datetime
    ) -> tuple[SyncNote | None, bool]:
        if trade.status is TradeStatus.OPEN:
            return await self._book_close(trade, positions, now)
        if trade.status is TradeStatus.UNKNOWN:
            return _remind(trade, now), False
        if trade.status is TradeStatus.PLACING and _orphaned(trade, now):
            return await self._sweep(trade, positions, now), False
        if trade.status is TradeStatus.AWAITING_APPROVAL and self._abandoned(trade, now):
            return await self._cancel_abandoned(trade, now), False
        return None, False

    def _abandoned(self, trade: TradeRef, now: datetime) -> bool:
        return trade.created_at is not None and now - trade.created_at > self.approval_orphan_after

    async def _cancel_abandoned(self, trade: TradeRef, now: datetime) -> SyncNote | None:
        """Free a pair whose trade waits for an approval no workflow will ever act on."""
        moved = await self._move(
            trade,
            TradeStatus.CANCELLED_STALE,
            event="recheck",
            detail={"reason": APPROVAL_ABANDONED},
            now=now,
            fields=TradeFields(reject_reason=APPROVAL_ABANDONED),
        )
        if not moved:
            return None
        title = f"Huỷ lệnh {trade.symbol} kẹt ở chờ duyệt (workflow đã dừng); cặp tiền được mở lại"
        return SyncNote(title=title, severity="warning")

    async def _book_close(
        self, trade: TradeRef, positions: list[Position], now: datetime
    ) -> tuple[SyncNote | None, bool]:
        if trade.opened_at is None or any(p.symbol == trade.symbol for p in positions):
            return None, False
        # WATCH: closed-pnl mang order id của lệnh ĐÓNG (không phải lệnh vào), nên khớp theo
        # symbol + thời gian: mỗi cặp chỉ có một lệnh sống nên không nhập nhằng. Chưa có bản ghi thì
        # chờ phút sau; nhiều bản ghi (đóng từng phần) thì cộng lại.
        records = await self.exchange.closed_pnl(trade.symbol, since=trade.opened_at)
        if not records:
            return None, False
        pnl = sum((r.pnl for r in records), Decimal(0))
        closed_at = max(r.closed_at for r in records)
        # `fees` để trống: pnl của sàn đã trừ phí và không tách riêng.
        fields = TradeFields(realized_pnl=pnl, closed_at=closed_at)
        moved = await self._move(
            trade,
            TradeStatus.CLOSED,
            event="closed",
            detail={"pnl": str(pnl)},
            now=now,
            fields=fields,
        )
        if not moved:
            return None, False
        return SyncNote(title=f"Đã đóng lệnh {trade.symbol}, PnL {pnl}", severity="info"), True

    async def _sweep(
        self, trade: TradeRef, positions: list[Position], now: datetime
    ) -> SyncNote | None:
        """Reconcile an orphaned `placing` trade by its `clOrdId`. Never resends the entry."""
        if trade.client_order_id is None:
            return await self._lost(trade, now)
        try:
            found = await self.exchange.find_order(trade.symbol, trade.client_order_id)
        except ExchangeError:
            return None  # cannot tell: ask again next minute, never guess
        if found is None:
            return await self._lost(trade, now)
        if not order_landed(found):
            reason = f"order_{found.status}"
            fields = TradeFields(reject_reason=reason)
            moved = await self._move(
                trade,
                TradeStatus.FAILED,
                event="order",
                detail={"reason": reason},
                now=now,
                fields=fields,
            )
            title = f"Lệnh {trade.symbol} bị sàn huỷ: {reason}"
            return SyncNote(title=title, severity="warning") if moved else None
        position = next((p for p in positions if p.symbol == trade.symbol), None)
        if position is None or _has_planned_stop(position, trade):
            return await self._open(trade, found, now)
        return await self._close_naked(trade, now)

    async def _open(self, trade: TradeRef, found: PlacedOrder, now: datetime) -> SyncNote | None:
        fields = TradeFields(exchange_order_id=found.exchange_order_id, entry_price=found.avg_price)
        detail = {"via": "sync", "exchange_order_id": found.exchange_order_id or ""}
        moved = await self._move(
            trade, TradeStatus.OPEN, event="order", detail=detail, now=now, fields=fields
        )
        if not moved:
            return None
        return SyncNote(title=f"Đối soát lệnh {trade.symbol}: đã vào lệnh", severity="info")

    async def _lost(self, trade: TradeRef, now: datetime) -> SyncNote | None:
        fields = TradeFields(reject_reason=ORDER_NOT_FOUND)
        moved = await self._move(
            trade,
            TradeStatus.UNKNOWN,
            event="alert",
            detail={"reason": ORDER_NOT_FOUND},
            now=now,
            fields=fields,
        )
        if not moved:
            return None
        title = f"Kiểm tra tay lệnh {trade.client_order_id}: sàn không có lệnh"
        return SyncNote(title=title, severity="critical")

    async def _close_naked(self, trade: TradeRef, now: datetime) -> SyncNote | None:
        """A position without the planned stop-loss: mark `unknown` FIRST, then close it once."""
        # WATCH: ghi `unknown` TRƯỚC khi gửi lệnh đóng. Activity này chạy dưới HTTP_CALL retry; nếu
        # lệnh đóng ném lỗi mà journal vẫn `placing` thì lần retry sẽ gửi đóng lần nữa. Có `unknown`
        # rồi thì lần sau không còn thấy `placing`. Cũng tra id `x...` trước: TradeWorkflow dùng
        # cùng id.
        fields = TradeFields(reject_reason=STOP_MISSING)
        moved = await self._move(
            trade,
            TradeStatus.UNKNOWN,
            event="alert",
            detail={"reason": STOP_MISSING},
            now=now,
            fields=fields,
        )
        if not moved:
            return None
        x_id = close_client_order_id(trade.id)
        outcome = await self._send_close_once(trade.symbol, x_id)
        title = (
            f"Vị thế {trade.symbol} thiếu SL đúng, {outcome}; kiểm tra tay {trade.client_order_id}"
        )
        return SyncNote(title=title, severity="critical")

    async def _send_close_once(self, symbol: str, client_order_id: str) -> str:
        try:
            earlier = await self.exchange.find_order(symbol, client_order_id)
            if earlier is not None:
                return _close_words(earlier, sent_now=False)
            placed = await self.exchange.close_position(symbol, client_order_id)
        except ExchangeRejected as err:
            if err.code == NO_POSITION_CODE:
                return "không còn vị thế"
            log.warning("sync_close_rejected", symbol=symbol, code=err.code)
            return "sàn từ chối lệnh đóng, vị thế còn"
        except ExchangeError as err:
            log.warning("sync_close_unconfirmed", symbol=symbol, error=type(err).__name__)
            return "lệnh đóng không rõ kết quả"
        return _close_words(placed, sent_now=True)

    async def _move(  # noqa: PLR0913 - the journal's own shape
        self,
        trade: TradeRef,
        to: TradeStatus,
        *,
        event: str,
        detail: dict[str, str],
        now: datetime,
        fields: TradeFields,
    ) -> bool:
        try:
            await self.journal.transition(
                trade.id, to, event=event, detail=detail, now=now, fields=fields
            )
        except InvalidTransition:
            # Its own workflow (or another sync) got there first: nothing left for us to do.
            return False
        return True

    async def _halted_with_positions(self, positions: list[Position]) -> list[SyncNote]:
        """Halted with a position still open: start a new kill round (if none runs) and alert.

        Khánh's decision (22/12/2026): an entry that lands after a kill run ended "not clean"
        must not wait for a human. `start` joins a running workflow (USE_EXISTING) and begins a
        NEW run after a finished one, whose close ids differ (the run id is part of them).
        """
        if not positions:
            return []
        halt = await self.risk_state.halt_state()
        if not halt.halted or halt.halt_id is None:
            return []
        symbols = ", ".join(sorted(p.symbol for p in positions))
        outcome = await self._restart_kill(halt.halt_id)
        title = f"Kill switch đang bật nhưng còn vị thế: {symbols}; {outcome}"
        return [SyncNote(title=title, severity="critical")]

    async def _restart_kill(self, halt_id: uuid.UUID) -> str:
        try:
            if await self.starter.is_running(halt_id):
                return "vòng kill đang chạy"
            await self.starter.start(halt_id)
        except KillSwitchNotStarted:
            log.warning("sync_kill_not_started", halt_id=str(halt_id))
            return "KHÔNG khởi động được vòng kill mới, gọi lại kill switch"
        return "đã khởi động vòng kill mới"


def _close_words(order: PlacedOrder, *, sent_now: bool) -> str:
    # WATCH: lệnh đóng bị huỷ mà không khớp gì thì vị thế KHÔNG SL vẫn còn: không báo "đã đóng".
    if not order_landed(order):
        return "lệnh đóng bị huỷ, vị thế còn"
    return "đã đóng khẩn cấp" if sent_now else "đã có lệnh đóng"


def _orphaned(trade: TradeRef, now: datetime) -> bool:
    return trade.opened_at is not None and now - trade.opened_at > PLACING_ORPHAN_AFTER


def _has_planned_stop(position: Position, trade: TradeRef) -> bool:
    # Same rule as `VerifyStopLoss`: the side and the exact planned stop; "some stop" is not enough.
    return position.side is trade.side and position.stop_loss == trade.stop_loss


def _remind(trade: TradeRef, now: datetime) -> SyncNote | None:
    if now.minute != UNKNOWN_REMINDER_MINUTE:
        return None
    return SyncNote(
        title=f"Lệnh {trade.symbol} ({trade.client_order_id}) đang `unknown`, cần người kiểm tra",
        severity="critical",
    )
