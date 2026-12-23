"""Sync (every minute): snapshot the account, book what the exchange closed, sweep orphans.

LEARN: sync là người đối soát cuối cùng giữa sàn và nhật ký. Nó KHÔNG BAO GIỜ gửi lệnh vào; chỉ
đóng vị thế thiếu SL (cùng quy tắc `x...` của TradeWorkflow) và ghi lại sự thật đã có trên sàn.
"""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Final, Literal, Protocol

import structlog

from hub_common.temporal.time import business_date
from trading.application.closing import close_evidence, own_fill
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
# Việc cần người xem được nhắc lại mỗi giờ (phút 0 của đồng hồ sync), không phải mỗi phút.
REMINDER_MINUTE: Final = 0
STOP_MISSING: Final = "stop_loss_missing"
APPROVAL_ABANDONED: Final = "approval_abandoned"
ORDER_NOT_FOUND: Final = "order_not_found"


class SyncRiskState(Protocol):
    async def record_day_start(self, *, day: date, equity: Decimal) -> None: ...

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
    risk_state: SyncRiskState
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
        # WATCH: mốc lỗ ngày là equity lúc 0 giờ VN, không phải lúc có tín hiệu đầu tiên (quyết
        # định #5): lỗ của vị thế qua đêm phải được tính. Đã có mốc thì lệnh này không đổi gì.
        await self.risk_state.record_day_start(day=business_date(now), equity=balance.equity)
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
            return await self._resolve_unknown(trade, positions, now)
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
        if _position_of(trade, positions) is not None:
            return None, False
        note = await self._close_on_evidence(trade, now)
        if note is not None:
            return note, True
        return _remind_flat(trade, now), False

    async def _close_on_evidence(self, trade: TradeRef, now: datetime) -> SyncNote | None:
        """`closed`, once closed-pnl covers the whole trade; None while it does not."""
        try:
            evidence = await close_evidence(self.exchange, trade)
        except ExchangeError as err:
            # WATCH: lỗi của MỘT cặp không được làm hỏng cả lượt sync: các thông báo đã có
            # (trạng thái đã commit nên không sinh lại được) và vòng kill mới vẫn phải đi. Phút sau
            # hỏi lại.
            log.warning("sync_closed_pnl_failed", symbol=trade.symbol, error=type(err).__name__)
            return None
        if evidence is None:
            return None
        # `fees` để trống: pnl của sàn đã trừ phí và không tách riêng. `entry_price` là giá khớp
        # thật: lúc mở, lệnh có thể còn `New` nên journal đang giữ giá của tín hiệu.
        fields = TradeFields(
            realized_pnl=evidence.pnl,
            closed_at=evidence.closed_at,
            entry_price=evidence.entry_price,
        )
        detail = {"pnl": str(evidence.pnl)}
        moved = await self._move(
            trade, TradeStatus.CLOSED, event="closed", detail=detail, now=now, fields=fields
        )
        if not moved:
            return None
        return SyncNote(title=f"Đã đóng lệnh {trade.symbol}, PnL {evidence.pnl}", severity="info")

    async def _resolve_unknown(
        self, trade: TradeRef, positions: list[Position], now: datetime
    ) -> tuple[SyncNote | None, bool]:
        """Leave `unknown` on exchange evidence only; without it a human is reminded."""
        position = _position_of(trade, positions)
        if position is None:
            note = await self._close_on_evidence(trade, now)
            return note or _remind(trade, now), note is not None
        # WATCH: vị thế không SL, hoặc ngược chiều, KHÔNG phải bằng chứng: giữ `unknown`.
        if position.stop_loss is None or position.side is not trade.side:
            return _remind(trade, now), False
        # WATCH: cùng cặp, cùng chiều, có SL vẫn có thể là vị thế người tự mở: lệnh vào của ta phải
        # đã khớp thì mới nhận vị thế đó.
        try:
            entry = await own_fill(self.exchange, trade)
        except ExchangeError as err:
            log.warning("sync_entry_lookup_failed", symbol=trade.symbol, error=type(err).__name__)
            entry = None
        if entry is None:
            return _remind(trade, now), False
        return await self._reopen(trade, position, now), False

    async def _reopen(self, trade: TradeRef, position: Position, now: datetime) -> SyncNote | None:
        stop = str(position.stop_loss)
        moved = await self._move(
            trade,
            TradeStatus.OPEN,
            event="stop_loss_verified",
            detail={"via": "sync", "stop_loss": stop},
            now=now,
            fields=TradeFields(entry_price=position.entry_price),
        )
        if not moved:
            return None
        if _has_planned_stop(position, trade):
            title = f"Lệnh {trade.symbol} hết `unknown`: vị thế còn trên sàn, có SL {stop}"
            return SyncNote(title=title, severity="info")
        title = f"Lệnh {trade.symbol} hết `unknown` với SL {stop}, khác kế hoạch {trade.stop_loss}"
        return SyncNote(title=title, severity="warning")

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
        position = _position_of(trade, positions)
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


def _position_of(trade: TradeRef, positions: list[Position]) -> Position | None:
    return next((p for p in positions if p.symbol == trade.symbol), None)


def _orphaned(trade: TradeRef, now: datetime) -> bool:
    return trade.opened_at is not None and now - trade.opened_at > PLACING_ORPHAN_AFTER


def _has_planned_stop(position: Position, trade: TradeRef) -> bool:
    # Same rule as `VerifyStopLoss`: the side and the exact planned stop; "some stop" is not enough.
    return position.side is trade.side and position.stop_loss == trade.stop_loss


def _remind(trade: TradeRef, now: datetime) -> SyncNote | None:
    if now.minute != REMINDER_MINUTE:
        return None
    return SyncNote(
        title=f"Lệnh {trade.symbol} ({trade.client_order_id}) đang `unknown`, cần người kiểm tra",
        severity="critical",
    )


def _remind_flat(trade: TradeRef, now: datetime) -> SyncNote | None:
    """An `open` trade without a position, long after its entry, whose close is not published."""
    if now.minute != REMINDER_MINUTE or not _orphaned(trade, now):
        return None
    return SyncNote(
        title=f"Lệnh {trade.symbol} ({trade.client_order_id}) hết vị thế, sàn chưa đủ closed-pnl",
        severity="warning",
    )
