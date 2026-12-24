"""Kill switch, API side: write `halted` first, then ask the workflow engine to close positions.

LEARN: thứ tự là toàn bộ ý nghĩa. `halted` nằm trong DB nên mọi lệnh mới bị chặn ngay cả khi
Temporal chết; workflow chỉ là phần dọn dẹp và gọi lại được (cùng `halt_id`, cùng workflow ID).
"""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

import structlog

from trading.application.ports import (
    KillSwitchStarter,
    OrderPlacer,
    PositionReader,
    RiskStateStore,
    TradeJournal,
)
from trading.application.sync import PLACING_ORPHAN_AFTER
from trading.application.trade import ReconcileOrder
from trading.domain.errors import (
    NO_POSITION_CODE,
    ExchangeError,
    ExchangeRejected,
    InvalidTransition,
    KillSwitchNotStarted,
)
from trading.domain.journal import ORDER_IN_FLIGHT_STATUSES, TradeFields, TradeStatus
from trading.domain.market import PlacedOrder
from trading.domain.trade import kill_close_client_order_id, order_landed

log = structlog.get_logger()

Clock = Callable[[], datetime]


@dataclass(frozen=True, slots=True, kw_only=True)
class KillSwitchStarted:
    halt_id: uuid.UUID
    workflow_id: str


@dataclass(frozen=True, slots=True, kw_only=True)
class ActivateKillSwitch:
    risk_state: RiskStateStore
    starter: KillSwitchStarter
    clock: Clock

    async def __call__(self, *, by: str) -> KillSwitchStarted:
        """Halt trading, then start the workflow.

        Raises:
            KillSwitchNotStarted: trading is halted but the workflow did not start; call again.
        """
        state = await self.risk_state.halt(by=by, now=self.clock())
        if state.halt_id is None:  # cannot happen after halt(); keeps the type honest
            message = "halted without a halt id"
            raise KillSwitchNotStarted(message)
        try:
            workflow_id = await self.starter.start(state.halt_id)
        # The starter's contract: only `KillSwitchNotStarted` means "engine unreachable". Anything
        # else is a bug and must surface as one (halted stays: it was written first).
        except KillSwitchNotStarted as err:
            log.warning("kill_switch_not_started", halt_id=str(state.halt_id), cause=str(err))
            message = "trading is halted, but the kill-switch workflow did not start; call again"
            raise KillSwitchNotStarted(message) from err
        return KillSwitchStarted(halt_id=state.halt_id, workflow_id=workflow_id)


@dataclass(frozen=True, slots=True, kw_only=True)
class ReleaseKillSwitch:
    """Turn the switch off, only after a clean post-halt snapshot and with no order in flight.

    The three conditions and the flip happen in one database transaction (`RiskStateStore.release`)
    that holds the halt row. A halt waits for it; a trade moving to `placing` takes a share lock on
    the same row (`SqlTradeJournal.transition`), so it either commits before release counts it or
    waits and then sees the true `halted` flag. Trades in other states are not locked.
    """

    risk_state: RiskStateStore
    clock: Clock

    async def __call__(self) -> None:
        """Raises:
        NotHalted: the switch is not on.
        NoSnapshotAfterHalt: no account snapshot taken strictly after the halt.
        PositionsStillOpen: that snapshot still shows a position.
        TradesStillLive: a trade is in `placing`, `open` or `unknown`.
        """
        await self.risk_state.release(now=self.clock())


# --- the worker side: what `KillSwitchWorkflow` asks of the exchange and the journal -----------


@dataclass(frozen=True, slots=True, kw_only=True)
class KillScan:
    """What is left to close: `symbols` has a position or a live order-bearing trade.

    `clean` means no position and no trade in `placing` (an entry may still land). An `unknown`
    trade does not stop `clean`: nothing more the workflow can do, and release stays blocked by it.
    """

    symbols: tuple[str, ...]
    clean: bool


@dataclass(frozen=True, slots=True, kw_only=True)
class CancelAllOrders:
    orders: OrderPlacer

    async def __call__(self) -> int:
        """Cancel every entry and conditional order; raises when it cannot cancel them all.

        WATCH: SL/TP của vị thế KHÔNG bị huỷ (code review C8): vòng kill có thể đóng hụt, và vị
        thế còn lại phải còn SL. Đóng được thì sàn tự gỡ SL/TP theo vị thế.
        """
        return await self.orders.cancel_all()


@dataclass(frozen=True, slots=True, kw_only=True)
class ScanKillState:
    exchange: PositionReader
    journal: TradeJournal

    async def __call__(self) -> KillScan:
        # WATCH: không dùng `positions()`: nó cần giá của MỌI cặp, nên một cặp mất giá là kill
        # switch không biết phải đóng cặp nào. Vị thế vừa chạm SL có thể còn trong danh sách; đóng
        # nó thì nhận `no_position`, lần quét sau sẽ sạch.
        held = await self.exchange.held_symbols()
        trades = await self.journal.live_trades()
        # Carried item (a): a symbol with a live trade is closed even without a visible position,
        # because its entry may land a moment later.
        symbols = held | {t.symbol for t in trades if t.status in ORDER_IN_FLIGHT_STATUSES}
        placing = any(t.status is TradeStatus.PLACING for t in trades)
        return KillScan(symbols=tuple(sorted(symbols)), clean=not held and not placing)


@dataclass(frozen=True, slots=True, kw_only=True)
class CloseForKill:
    """Close the whole position of one symbol at market (NO_RETRY at the activity)."""

    orders: OrderPlacer

    async def __call__(
        self, halt_id: uuid.UUID, symbol: str, run: str, attempt: int
    ) -> PlacedOrder | None:
        """The close order, or None when the exchange says there is no position to close.

        WATCH: đóng lại ở vòng sau là an toàn: `close_position` chỉ đóng vị thế HIỆN CÓ của
        symbol (reduce-only, không đảo chiều); hết vị thế thì adapter trả `NO_POSITION_CODE`. Đây
        KHÔNG phải lý do để gửi lại lệnh VÀO.
        """
        client_order_id = kill_close_client_order_id(halt_id, symbol, run=run, attempt=attempt)
        try:
            return await self.orders.close_position(symbol, client_order_id)
        except ExchangeRejected as err:
            if err.code == NO_POSITION_CODE:
                return None
            raise


@dataclass(frozen=True, slots=True, kw_only=True)
class SettleKilledTrades:
    """Resolve `placing` trades from the exchange's answer, only the ones nobody else is writing."""

    orders: OrderPlacer
    journal: TradeJournal
    clock: Clock

    async def __call__(self) -> int:
        """How many `placing` trades are still unresolved.

        WATCH: TradeWorkflow của một lệnh `placing` còn trẻ đang chạy và là người ghi duy nhất của
        nó; kill switch chỉ ĐỌC (và báo chưa sạch). Chỉ lệnh cũ hơn `PLACING_ORPHAN_AFTER` mới bị
        ghi, bằng chuyển trạng thái có kiểm tra (bị chặn nếu hàng đã đổi).
        """
        now = self.clock()
        remaining = 0
        for trade in await self.journal.live_trades():
            if trade.status is not TradeStatus.PLACING:
                continue
            young = trade.opened_at is None or now - trade.opened_at <= PLACING_ORPHAN_AFTER
            if young or not await self._settle(trade.id, trade.symbol, trade.client_order_id, now):
                remaining += 1
        return remaining

    async def _settle(
        self, trade_id: uuid.UUID, symbol: str, client_order_id: str | None, now: datetime
    ) -> bool:
        if client_order_id is None:
            return False
        try:
            found = await self.orders.find_order(symbol, client_order_id)
        except ExchangeError:
            return False
        if found is None:
            return False
        landed = order_landed(found)
        to = TradeStatus.OPEN if landed else TradeStatus.FAILED
        fields = TradeFields(exchange_order_id=found.exchange_order_id, entry_price=found.avg_price)
        try:
            await self.journal.transition(
                trade_id,
                to,
                event="order",
                detail={"via": "kill_switch", "status": found.status},
                now=now,
                fields=fields,
            )
        except InvalidTransition:
            return True  # its workflow moved it meanwhile: resolved, by someone else
        return True


@dataclass(frozen=True, slots=True, kw_only=True)
class KillSwitchUseCases:
    """Everything `KillSwitchActivities` calls; built once by bootstrap."""

    cancel: CancelAllOrders
    scan: ScanKillState
    close: CloseForKill
    reconcile: ReconcileOrder
    settle: SettleKilledTrades
