"""The whitelist: the only restarts `ops` may ask the host for."""

import dataclasses
import uuid

import pytest

from ops.domain.errors import (
    InvalidApprovalId,
    OpsError,
    PlaybookNotAllowed,
    ServiceNotAllowed,
)
from ops.domain.playbooks import Playbook, PlaybookRequest, RestartableService, allow

APPROVAL = "0190f3c2-7a51-7c3e-9d42-5b1f0c8e6a10"


@pytest.mark.parametrize("service", ["learning-worker", "trading-worker"])
def test_a_worker_may_be_restarted(service: str) -> None:
    request = allow("restart_service", service, APPROVAL)

    assert request == PlaybookRequest(
        playbook=Playbook.RESTART_SERVICE,
        service=RestartableService(service),
        approval_id=uuid.UUID(APPROVAL),
    )


def test_a_request_carries_checked_types_and_not_the_text_it_came_from() -> None:
    request = allow("restart_service", "learning-worker", APPROVAL)

    # A StrEnum equals its text, so `==` alone would accept a plain string here.
    assert isinstance(request.playbook, Playbook)
    assert isinstance(request.service, RestartableService)
    assert isinstance(request.approval_id, uuid.UUID)


def test_a_checked_request_cannot_be_changed_afterwards() -> None:
    request = allow("restart_service", "learning-worker", APPROVAL)

    with pytest.raises(dataclasses.FrozenInstanceError):
        request.service = RestartableService.TRADING_WORKER  # type: ignore[misc]


@pytest.mark.parametrize(
    "playbook", ["site.yaml", "../site", "restart_service.yaml", "", "RESTART_SERVICE"]
)
def test_playbook_outside_the_whitelist_is_refused(playbook: str) -> None:
    with pytest.raises(PlaybookNotAllowed):
        allow(playbook, "learning-worker", APPROVAL)


@pytest.mark.parametrize(
    "service", ["core", "postgres", "learning-worker; id", "{{ lookup('pipe','id') }}"]
)
def test_service_outside_the_whitelist_is_refused(service: str) -> None:
    with pytest.raises(ServiceNotAllowed):
        allow("restart_service", service, APPROVAL)


@pytest.mark.parametrize("approval_id", ["", "42", f"{APPROVAL}; id"])
def test_an_approval_id_that_is_not_a_uuid_is_refused(approval_id: str) -> None:
    with pytest.raises(InvalidApprovalId):
        allow("restart_service", "learning-worker", approval_id)


@pytest.mark.parametrize("error", [PlaybookNotAllowed, ServiceNotAllowed, InvalidApprovalId])
def test_every_refusal_is_an_ops_error(error: type[Exception]) -> None:
    assert issubclass(error, OpsError)


def test_a_refusal_keeps_the_error_that_caused_it() -> None:
    with pytest.raises(ServiceNotAllowed) as refusal:
        allow("restart_service", "core", APPROVAL)

    assert isinstance(refusal.value.__cause__, ValueError)
