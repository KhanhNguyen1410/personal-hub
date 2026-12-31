"""An incident: one component was down, somebody was asked, and this is what came of it."""

import uuid
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class IncidentStatus(StrEnum):
    AWAITING_APPROVAL = "awaiting_approval"
    RESTARTING = "restarting"
    RESTARTED = "restarted"
    RECOVERED = "recovered"
    DECLINED = "declined"
    EXPIRED = "expired"
    FAILED = "failed"


class RunStatus(StrEnum):
    RUNNING = "running"
    RESTARTED = "restarted"
    REFUSED = "refused"
    BUSY = "busy"
    FAILED = "failed"


@dataclass(frozen=True, slots=True, kw_only=True)
class Incident:
    id: uuid.UUID
    component: str
    status: IncidentStatus
    detail: str
    approval_id: uuid.UUID | None
    opened_at: datetime
    closed_at: datetime | None


@dataclass(frozen=True, slots=True, kw_only=True)
class NewIncident:
    id: uuid.UUID
    component: str
    detail: str
    workflow_id: str
    opened_at: datetime


@dataclass(frozen=True, slots=True, kw_only=True)
class PlaybookRun:
    """One request to the host. Written before it is sent, so a lost answer leaves a trace."""

    id: uuid.UUID
    playbook: str
    service: str
    status: RunStatus
    reason: str | None
    requested_at: datetime
    finished_at: datetime | None


@dataclass(frozen=True, slots=True, kw_only=True)
class RunResult:
    """What the host answered, or why there is no answer."""

    status: RunStatus
    reason: str = ""  # a slug such as "not-approved"; empty when restarted


@dataclass(frozen=True, slots=True, kw_only=True)
class IncidentDetail:
    incident: Incident
    runs: tuple[PlaybookRun, ...]
