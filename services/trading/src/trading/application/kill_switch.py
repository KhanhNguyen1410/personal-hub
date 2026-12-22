"""Kill switch, API side: write `halted` first, then ask the workflow engine to close positions.

LEARN: thứ tự là toàn bộ ý nghĩa. `halted` nằm trong DB nên mọi lệnh mới bị chặn ngay cả khi
Temporal chết; workflow chỉ là phần dọn dẹp và gọi lại được (cùng `halt_id`, cùng workflow ID).
"""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

import structlog

from trading.application.ports import KillSwitchStarter, RiskStateStore
from trading.domain.errors import KillSwitchNotStarted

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
