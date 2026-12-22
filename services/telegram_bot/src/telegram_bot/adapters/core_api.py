"""`ApprovalApi` over HTTP: `POST {core}/v1/approvals/{id}/decision` with a service token."""

import uuid
from collections.abc import Mapping
from typing import Final

import httpx
import structlog

from hub_common.auth import AuthError
from telegram_bot.application.ports import DecisionResult
from telegram_bot.domain.callbacks import Verdict
from telegram_bot.domain.errors import CoreUnavailable

log = structlog.get_logger()

OK: Final = 200
PROBLEM_PREFIX: Final = "urn:hub:problem:"
DECISIONS: Final[Mapping[Verdict, str]] = {Verdict.APPROVE: "approve", Verdict.REJECT: "reject"}
RESULTS: Final[Mapping[str, DecisionResult]] = {
    "approval-already-decided": DecisionResult.ALREADY_DECIDED,
    "approval-expired": DecisionResult.EXPIRED,
    "approval-not-found": DecisionResult.NOT_FOUND,
}


class CoreApprovalApi:
    def __init__(self, http: httpx.AsyncClient) -> None:
        """`http` has `base_url` = core and `auth` = ServiceTokenAuth for client `telegram-bot`."""
        self._http = http

    async def decide(self, approval_id: uuid.UUID, verdict: Verdict) -> DecisionResult:
        try:
            response = await self._http.post(
                f"/v1/approvals/{approval_id}/decision", json={"decision": DECISIONS[verdict]}
            )
        # ServiceTokenUnavailable/Rejected are AuthErrors: no token, no decision.
        except (httpx.HTTPError, AuthError) as err:
            message = f"core unreachable: {type(err).__name__}"
            raise CoreUnavailable(message) from err
        if response.status_code == OK:
            return DecisionResult.APPLIED
        result = RESULTS.get(_slug(response))
        if result is None:
            # 5xx is core's trouble; 401/403/422 means our config is wrong. Both: try later.
            log.error("telegram_core_unexpected", status=response.status_code)
            message = f"core answered {response.status_code}"
            raise CoreUnavailable(message)
        return result


def _slug(response: httpx.Response) -> str:
    try:
        kind = response.json().get("type", "")
    except ValueError:
        return ""
    return kind.removeprefix(PROBLEM_PREFIX) if isinstance(kind, str) else ""
