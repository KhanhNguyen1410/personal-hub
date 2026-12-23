"""What the use cases need from outside: core's approvals, trading's kill switch, sending."""

import uuid
from enum import StrEnum
from typing import Protocol

from telegram_bot.domain.callbacks import Verdict


class DecisionResult(StrEnum):
    APPLIED = "applied"
    ALREADY_DECIDED = "already_decided"
    EXPIRED = "expired"
    NOT_FOUND = "not_found"


class KillResult(StrEnum):
    STARTED = "started"
    NOT_STARTED = "not_started"  # trading is halted, its close-out workflow is not running


class TradingApi(Protocol):
    async def activate_kill_switch(self) -> KillResult:
        """Stop all trading; safe to call again.

        Raises:
            TradingUnavailable: nothing confirms that trading is halted.
        """
        ...


class ApprovalApi(Protocol):
    async def decide(self, approval_id: uuid.UUID, verdict: Verdict) -> DecisionResult:
        """Raises:
        CoreUnavailable: core could not be asked; the user may press again.
        """
        ...


class Messenger(Protocol):
    async def send(self, text: str, *, approval_id: uuid.UUID | None) -> None:
        """Send to the owner's chat; with `approval_id`, add Approve and Reject buttons.

        Raises:
            TelegramUnavailable: the Bot API refused or did not answer.
        """
        ...
