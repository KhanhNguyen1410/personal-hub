"""Fakes of the bot's ports."""

import uuid

from telegram_bot.application.ports import DecisionResult
from telegram_bot.domain.callbacks import Verdict
from telegram_bot.domain.errors import CoreUnavailable


class FakeApprovalApi:
    def __init__(self, result: DecisionResult = DecisionResult.APPLIED) -> None:
        self.result = result
        self.down = False
        self.calls: list[tuple[uuid.UUID, Verdict]] = []

    async def decide(self, approval_id: uuid.UUID, verdict: Verdict) -> DecisionResult:
        self.calls.append((approval_id, verdict))
        if self.down:
            message = "core is down"
            raise CoreUnavailable(message)
        return self.result
