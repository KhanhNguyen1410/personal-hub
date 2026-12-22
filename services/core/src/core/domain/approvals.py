"""Approval requests: a workflow asks a person; the decision lives here (ADR-012)."""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Final

from core.domain.errors import DecisionNotAllowed

MIN_TTL: Final = timedelta(seconds=30)
MAX_TTL: Final = timedelta(days=1)
TELEGRAM_SUBJECT: Final = "client:telegram-bot"


class ApprovalStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    EXPIRED = "expired"


class DecisionChannel(StrEnum):
    HUB = "hub"
    TELEGRAM = "telegram"


class Decision(StrEnum):
    APPROVE = "approve"
    REJECT = "reject"

    @property
    def status(self) -> ApprovalStatus:
        return ApprovalStatus.APPROVED if self is Decision.APPROVE else ApprovalStatus.REJECTED


@dataclass(frozen=True, slots=True, kw_only=True)
class NewApproval:
    kind: str
    title: str
    details: Mapping[str, object]
    workflow_id: str
    # The caller's key: the same key twice is one approval (a retried activity).
    idempotency_key: str
    ttl: timedelta


@dataclass(frozen=True, slots=True, kw_only=True)
class Approval:
    id: uuid.UUID
    kind: str
    title: str
    details: Mapping[str, object]
    status: ApprovalStatus
    workflow_id: str
    idempotency_key: str
    created_at: datetime
    expires_at: datetime
    decided_at: datetime | None = None
    decided_via: DecisionChannel | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class DecisionRecord:
    """Who decided what, through which channel: written with the decision, audited with it."""

    status: ApprovalStatus
    channel: DecisionChannel
    actor: str


def channel_for(subject: str) -> DecisionChannel:
    """The channel a decision came through, from the token's `sub`.

    # WATCH: kênh lấy từ token, không bao giờ từ body: nếu không, ai cũng ghi được "telegram".

    Raises:
        DecisionNotAllowed: the subject is a service other than `telegram-bot`.
    """
    if subject == TELEGRAM_SUBJECT:
        return DecisionChannel.TELEGRAM
    try:
        uuid.UUID(subject)
    except ValueError as err:
        raise DecisionNotAllowed from err
    return DecisionChannel.HUB
