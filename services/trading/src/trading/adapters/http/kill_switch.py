"""`/v1/kill-switch`: stop all trading (`trading:kill`) and turn it back on (`trading:execute`)."""

import uuid
from typing import Final

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel

from hub_common.auth import TokenClaims, require_scope
from trading.application.kill_switch import ActivateKillSwitch, ReleaseKillSwitch

KILL = Depends(require_scope("trading:kill"))
EXECUTE = Depends(require_scope("trading:execute"))
TELEGRAM_SUBJECT: Final = "client:telegram-bot"


class KillSwitchOut(BaseModel):
    halted: bool
    halt_id: uuid.UUID
    workflow_id: str


class ReleasedOut(BaseModel):
    halted: bool


def channel_for(subject: str) -> str:
    """Which channel pressed the button, from the token's `sub`, never from the body.

    WATCH: một subject lạ vẫn được dừng giao dịch (ghi `hub`): kill switch lỗi về phía an toàn.
    """
    return "telegram" if subject == TELEGRAM_SUBJECT else "hub"


def build_kill_switch_router(activate: ActivateKillSwitch, release: ReleaseKillSwitch) -> APIRouter:
    router = APIRouter(prefix="/v1/kill-switch", tags=["kill-switch"])

    @router.post("", status_code=status.HTTP_202_ACCEPTED)
    async def kill(claims: TokenClaims = KILL) -> KillSwitchOut:
        started = await activate(by=channel_for(claims.subject))
        return KillSwitchOut(halted=True, halt_id=started.halt_id, workflow_id=started.workflow_id)

    @router.post("/release", dependencies=[EXECUTE])
    async def release_switch() -> ReleasedOut:
        await release()
        return ReleasedOut(halted=False)

    return router
