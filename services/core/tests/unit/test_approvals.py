"""Approval rules and use cases, with in-memory fakes."""

import uuid
from dataclasses import replace
from datetime import datetime, timedelta

import pytest
from core_fakes import NOW, Clock, FakeNotifier

from core.application.approvals import CreateApproval, DecideApproval, ExpireApproval
from core.domain.approvals import (
    Approval,
    ApprovalStatus,
    Decision,
    DecisionChannel,
    DecisionRecord,
    NewApproval,
    channel_for,
)
from core.domain.errors import (
    ApprovalAlreadyDecided,
    ApprovalExpired,
    ApprovalNotFound,
    DecisionNotAllowed,
)

USER = str(uuid.UUID(int=7))
BOT = "client:telegram-bot"


def test_channel_is_telegram_for_bot_client() -> None:
    assert channel_for(BOT) is DecisionChannel.TELEGRAM


def test_channel_is_hub_for_user_subject() -> None:
    assert channel_for(USER) is DecisionChannel.HUB


@pytest.mark.parametrize("subject", ["client:learning-worker", "client:core", "nobody", ""])
def test_other_clients_cannot_decide(subject: str) -> None:
    with pytest.raises(DecisionNotAllowed):
        channel_for(subject)


def new(key: str = "wf:run:k:1", ttl: timedelta = timedelta(hours=2)) -> NewApproval:
    return NewApproval(
        kind="reschedule",
        title="Dời 2 task",
        details={"count": "2"},
        workflow_id="learning.morning-plan",
        idempotency_key=key,
        ttl=ttl,
    )


class FakeApprovals:
    """Same contract as the SQL repository, minus concurrency."""

    def __init__(self) -> None:
        self.rows: dict[uuid.UUID, Approval] = {}
        self.decided: list[tuple[uuid.UUID, str]] = []

    async def add(self, item: NewApproval, *, now: datetime) -> tuple[Approval, bool]:
        for row in self.rows.values():
            if row.idempotency_key == item.idempotency_key:
                return row, False
        approval = Approval(
            id=uuid.uuid4(),
            kind=item.kind,
            title=item.title,
            details=item.details,
            status=ApprovalStatus.PENDING,
            workflow_id=item.workflow_id,
            idempotency_key=item.idempotency_key,
            created_at=now,
            expires_at=now + item.ttl,
        )
        self.rows[approval.id] = approval
        return approval, True

    async def get(self, approval_id: uuid.UUID) -> Approval | None:
        return self.rows.get(approval_id)

    async def list_recent(
        self,
        *,
        status: ApprovalStatus | None,
        limit: int,
        after: tuple[datetime, uuid.UUID] | None,  # noqa: ARG002 - not needed by these tests
    ) -> list[Approval]:
        rows = [row for row in self.rows.values() if status is None or row.status is status]
        return rows[:limit]

    async def expire(self, approval_id: uuid.UUID, *, now: datetime) -> Approval | None:
        row = self.rows.get(approval_id)
        if row is not None and row.status is ApprovalStatus.PENDING:
            row = self.rows[approval_id] = replace(
                row, status=ApprovalStatus.EXPIRED, decided_at=now
            )
        return row

    async def decide(
        self,
        approval_id: uuid.UUID,
        record: DecisionRecord,
        *,
        now: datetime,
    ) -> Approval | None:
        row = self.rows.get(approval_id)
        if row is None or row.status is not ApprovalStatus.PENDING or row.expires_at <= now:
            return None
        decided = replace(row, status=record.status, decided_via=record.channel, decided_at=now)
        self.rows[approval_id] = decided
        self.decided.append((approval_id, record.actor))
        return decided


class SpySignaler:
    def __init__(self) -> None:
        self.woken: list[tuple[str, uuid.UUID]] = []

    async def wake(self, workflow_id: str, approval_id: uuid.UUID) -> None:
        self.woken.append((workflow_id, approval_id))


@pytest.fixture
def repo() -> FakeApprovals:
    return FakeApprovals()


@pytest.fixture
def clock() -> Clock:
    return Clock()


async def test_create_notifies_only_the_first_time(repo: FakeApprovals, clock: Clock) -> None:
    notifier = FakeNotifier()
    create = CreateApproval(repository=repo, clock=clock, notifier=notifier)

    first, created = await create(new())
    again, created_again = await create(new())

    assert (created, created_again) == (True, False)
    assert again.id == first.id
    assert notifier.events == [("approval_requested", "info")]
    assert first.expires_at == NOW + timedelta(hours=2)


async def decide_setup(
    repo: FakeApprovals, clock: Clock
) -> tuple[DecideApproval, Approval, SpySignaler]:
    approval, _ = await CreateApproval(repository=repo, clock=clock, notifier=FakeNotifier())(new())
    signaler = SpySignaler()
    return DecideApproval(repository=repo, clock=clock, signaler=signaler), approval, signaler


async def test_decision_is_applied_then_workflow_is_woken(
    repo: FakeApprovals, clock: Clock
) -> None:
    decide, approval, signaler = await decide_setup(repo, clock)

    result = await decide(approval_id=approval.id, decision=Decision.APPROVE, subject=BOT)

    assert (result.status, result.decided_via) == (
        ApprovalStatus.APPROVED,
        DecisionChannel.TELEGRAM,
    )
    assert signaler.woken == [("learning.morning-plan", approval.id)]
    assert repo.decided == [(approval.id, BOT)]


async def test_second_decision_is_already_decided_and_wakes_nobody(
    repo: FakeApprovals, clock: Clock
) -> None:
    decide, approval, signaler = await decide_setup(repo, clock)
    await decide(approval_id=approval.id, decision=Decision.APPROVE, subject=USER)

    with pytest.raises(ApprovalAlreadyDecided):
        await decide(approval_id=approval.id, decision=Decision.REJECT, subject=BOT)

    assert len(signaler.woken) == 1


async def test_decision_after_deadline_is_expired(repo: FakeApprovals, clock: Clock) -> None:
    decide, approval, signaler = await decide_setup(repo, clock)
    clock.advance(hours=2)

    with pytest.raises(ApprovalExpired):
        await decide(approval_id=approval.id, decision=Decision.APPROVE, subject=USER)

    assert signaler.woken == []


async def test_unknown_approval_is_not_found(repo: FakeApprovals, clock: Clock) -> None:
    decide, _, _ = await decide_setup(repo, clock)

    with pytest.raises(ApprovalNotFound):
        await decide(approval_id=uuid.uuid4(), decision=Decision.APPROVE, subject=USER)


async def test_foreign_client_is_refused_before_touching_the_row(
    repo: FakeApprovals, clock: Clock
) -> None:
    decide, approval, _ = await decide_setup(repo, clock)

    with pytest.raises(DecisionNotAllowed):
        await decide(approval_id=approval.id, decision=Decision.APPROVE, subject="client:core")

    assert repo.rows[approval.id].status is ApprovalStatus.PENDING


async def test_expire_unknown_approval_is_not_found(repo: FakeApprovals, clock: Clock) -> None:
    with pytest.raises(ApprovalNotFound):
        await ExpireApproval(repository=repo, clock=clock)(uuid.uuid4())
