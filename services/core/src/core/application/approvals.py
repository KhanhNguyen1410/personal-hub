"""Create, decide and expire approval requests (spec §4.4, ADR-012).

# LEARN: DB là sự thật, signal chỉ để đánh thức. Commit quyết định trước rồi mới signal: signal mất
# thì workflow vẫn đọc DB lúc tới hạn; ngược lại signal trước commit có thể báo một quyết định
# chưa tồn tại.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime

from core.application.ports import ApprovalRepository, ApprovalSignaler, Clock, Notifier
from core.domain.approvals import (
    Approval,
    ApprovalStatus,
    Decision,
    DecisionRecord,
    NewApproval,
    channel_for,
)
from core.domain.errors import ApprovalAlreadyDecided, ApprovalExpired, ApprovalNotFound


@dataclass(frozen=True, slots=True, kw_only=True)
class CreateApproval:
    repository: ApprovalRepository
    clock: Clock
    notifier: Notifier

    async def __call__(self, item: NewApproval) -> tuple[Approval, bool]:
        """The approval and whether this call created it (False: same idempotency key)."""
        approval, created = await self.repository.add(item, now=self.clock())
        if created:
            # After the commit: the bot's buttons must point at a row that exists.
            await self.notifier.notify(
                "approval_requested",
                severity="info",
                details={"approval_id": str(approval.id), "title": approval.title},
            )
        return approval, created


@dataclass(frozen=True, slots=True, kw_only=True)
class DecideApproval:
    """# JAVA≈: một @Transactional service; transaction nằm trong `repository.decide`."""

    repository: ApprovalRepository
    clock: Clock
    signaler: ApprovalSignaler

    async def __call__(
        self, *, approval_id: uuid.UUID, decision: Decision, subject: str
    ) -> Approval:
        """Apply `decision` as the token's subject.

        Raises:
            DecisionNotAllowed: the subject is a service other than telegram-bot.
            ApprovalNotFound: no such approval.
            ApprovalExpired: its deadline passed (or it was expired) before this decision.
            ApprovalAlreadyDecided: someone decided first.
        """
        channel = channel_for(subject)
        now = self.clock()
        record = DecisionRecord(status=decision.status, channel=channel, actor=subject)
        decided = await self.repository.decide(approval_id, record, now=now)
        if decided is None:
            raise await self._why_not(approval_id, now)
        await self.signaler.wake(decided.workflow_id, decided.id)
        return decided

    async def _why_not(
        self, approval_id: uuid.UUID, now: datetime
    ) -> ApprovalNotFound | ApprovalExpired | ApprovalAlreadyDecided:
        current = await self.repository.get(approval_id)
        if current is None:
            return ApprovalNotFound()
        if current.status is ApprovalStatus.EXPIRED or (
            current.status is ApprovalStatus.PENDING and current.expires_at <= now
        ):
            return ApprovalExpired()
        return ApprovalAlreadyDecided()


@dataclass(frozen=True, slots=True, kw_only=True)
class ExpireApproval:
    repository: ApprovalRepository
    clock: Clock

    async def __call__(self, approval_id: uuid.UUID) -> Approval:
        """The final state: expired now, or the decision that won the race.

        Raises:
            ApprovalNotFound: no such approval.
        """
        approval = await self.repository.expire(approval_id, now=self.clock())
        if approval is None:
            raise ApprovalNotFound
        return approval
