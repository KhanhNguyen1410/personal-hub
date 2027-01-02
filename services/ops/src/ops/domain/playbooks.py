"""The whitelist: the only things `ops` may ask the host to do (ADR-022)."""

import uuid
from dataclasses import dataclass
from enum import StrEnum

from ops.domain.errors import InvalidApprovalId, PlaybookNotAllowed, ServiceNotAllowed


class Playbook(StrEnum):
    RESTART_SERVICE = "restart_service"


class RestartableService(StrEnum):
    LEARNING_WORKER = "learning-worker"
    TRADING_WORKER = "trading-worker"


@dataclass(frozen=True, slots=True, kw_only=True)
class PlaybookRequest:
    playbook: Playbook
    service: RestartableService
    approval_id: uuid.UUID


def allow(playbook: str, service: str, approval_id: str) -> PlaybookRequest:
    """Turn three untrusted strings into a checked request."""
    try:
        checked_playbook = Playbook(playbook)
    except ValueError as err:
        message = f"playbook not allowed: {playbook!r}"
        raise PlaybookNotAllowed(message) from err
    try:
        checked_service = RestartableService(service)
    except ValueError as err:
        message = f"service not allowed: {service!r}"
        raise ServiceNotAllowed(message) from err
    try:
        checked_approval_id = uuid.UUID(approval_id)
    except ValueError as err:
        message = f"approval_id not a UUID: {approval_id!r}"
        raise InvalidApprovalId(message) from err
    return PlaybookRequest(
        playbook=checked_playbook,
        service=checked_service,
        approval_id=checked_approval_id,
    )
