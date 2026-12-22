"""Notifications: one copy in the database for the Hub, others pushed to Telegram."""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

type Severity = Literal["info", "warning", "critical"]


@dataclass(frozen=True, slots=True, kw_only=True)
class Message:
    """What a person reads: a title, a body and, for approvals, the approval to open."""

    title: str
    body: str
    approval_id: uuid.UUID | None


@dataclass(frozen=True, slots=True, kw_only=True)
class Notification:
    id: uuid.UUID
    event: str
    severity: Severity
    message: Message
    details: Mapping[str, object]
    created_at: datetime
    read_at: datetime | None = None
