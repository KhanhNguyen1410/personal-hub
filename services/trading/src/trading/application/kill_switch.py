"""Kill switch, API side: write `halted` first, then ask the workflow engine to close positions.

LEARN: thứ tự là toàn bộ ý nghĩa. `halted` nằm trong DB nên mọi lệnh mới bị chặn ngay cả khi
Temporal chết; workflow chỉ là phần dọn dẹp và gọi lại được (cùng `halt_id`, cùng workflow ID).
"""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

import structlog

from trading.application.ports import KillSwitchStarter, RiskStateStore, SnapshotStore
from trading.domain.errors import KillSwitchNotStarted, NotHalted, PositionsStillOpen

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
        # Any engine failure must leave halted=True and answer 503, so no narrower type is safe.
        except Exception as err:
            log.warning(
                "kill_switch_not_started", halt_id=str(state.halt_id), error=type(err).__name__
            )
            message = "trading is halted, but the kill-switch workflow did not start; call again"
            raise KillSwitchNotStarted(message) from err
        return KillSwitchStarted(halt_id=state.halt_id, workflow_id=workflow_id)


@dataclass(frozen=True, slots=True, kw_only=True)
class ReleaseKillSwitch:
    risk_state: RiskStateStore
    snapshots: SnapshotStore
    clock: Clock

    async def __call__(self) -> None:
        """Turn the switch off, unless a position is still open.

        Raises:
            NotHalted: the switch is not on.
            PositionsStillOpen: the last sync still saw a position.
        """
        if not await self.risk_state.is_halted():
            message = "the kill switch is not on"
            raise NotHalted(message)
        # WATCH: dựa vào snapshot của sync gần nhất, không gọi sàn: snapshot cũ có thể đã lỗi thời.
        # Task 8 phải bảo đảm sync chạy mỗi phút và Task 9 hiện `snapshot_at` để người đọc thấy.
        snapshot = await self.snapshots.latest()
        if snapshot is not None and snapshot.positions:
            message = f"{len(snapshot.positions)} position(s) still open on the exchange"
            raise PositionsStillOpen(message)
        await self.risk_state.release(now=self.clock())
