"""`/v1/approvals`: workers create and expire, people and telegram-bot decide. Thin."""

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status
from pydantic import BaseModel, Field

from core.adapters.http.paging import DEFAULT_LIMIT, LimitQuery, decode_cursor, encode_cursor
from core.application.approvals import CreateApproval, DecideApproval, ExpireApproval
from core.application.ports import ApprovalRepository
from core.domain.approvals import (
    MAX_TTL,
    MIN_TTL,
    Approval,
    ApprovalStatus,
    Decision,
    DecisionChannel,
    NewApproval,
)
from core.domain.errors import ApprovalNotFound
from hub_common.auth import TokenClaims, require_scope

CREATE = Depends(require_scope("approval:create"))
READ = Depends(require_scope("approval:read"))
MAX_TEXT = 200
MAX_KEY = 300


class ApprovalIn(BaseModel):
    kind: Annotated[str, Field(min_length=1, max_length=MAX_TEXT)]
    title: Annotated[str, Field(min_length=1, max_length=MAX_TEXT)]
    details: dict[str, object] = Field(default_factory=dict)
    workflow_id: Annotated[str, Field(min_length=1, max_length=MAX_KEY)]
    idempotency_key: Annotated[str, Field(min_length=1, max_length=MAX_KEY)]
    ttl_seconds: Annotated[
        int, Field(ge=int(MIN_TTL.total_seconds()), le=int(MAX_TTL.total_seconds()))
    ]


class DecisionIn(BaseModel):
    # Only the decision: the channel comes from the token (decision #10).
    decision: Decision


class ApprovalOut(BaseModel):
    id: uuid.UUID
    kind: str
    title: str
    details: dict[str, object]
    status: ApprovalStatus
    workflow_id: str
    created_at: datetime
    expires_at: datetime
    decided_at: datetime | None
    decided_via: DecisionChannel | None


class ApprovalPage(BaseModel):
    items: list[ApprovalOut]
    next_cursor: str | None


@dataclass(frozen=True, slots=True, kw_only=True)
class ApprovalsDeps:
    approvals: ApprovalRepository
    create: CreateApproval
    decide: DecideApproval
    expire: ExpireApproval


def build_approvals_router(deps: ApprovalsDeps) -> APIRouter:
    router = APIRouter(prefix="/v1/approvals", tags=["approvals"])

    @router.post("", dependencies=[CREATE], status_code=status.HTTP_201_CREATED)
    async def create_approval(body: ApprovalIn, response: Response) -> ApprovalOut:
        values = body.model_dump(exclude={"ttl_seconds"})
        item = NewApproval(**values, ttl=timedelta(seconds=body.ttl_seconds))
        approval, created = await deps.create(item)
        if not created:
            response.status_code = status.HTTP_200_OK
        return _out(approval)

    @router.get("", dependencies=[READ])
    async def list_approvals(
        state: Annotated[ApprovalStatus | None, Query(alias="status")] = None,
        limit: LimitQuery = DEFAULT_LIMIT,
        cursor: str | None = None,
    ) -> ApprovalPage:
        after = decode_cursor(cursor) if cursor else None
        items = await deps.approvals.list_recent(status=state, limit=limit, after=after)
        last = items[-1] if len(items) == limit else None
        return ApprovalPage(
            items=[_out(item) for item in items],
            next_cursor=encode_cursor(last.created_at, last.id) if last else None,
        )

    @router.get("/{approval_id}", dependencies=[READ])
    async def get_approval(approval_id: uuid.UUID) -> ApprovalOut:
        approval = await deps.approvals.get(approval_id)
        if approval is None:
            raise ApprovalNotFound
        return _out(approval)

    @router.post("/{approval_id}/decision")
    async def decide_approval(
        approval_id: uuid.UUID,
        body: DecisionIn,
        claims: TokenClaims = Depends(require_scope("approval:decide")),  # noqa: B008
    ) -> ApprovalOut:
        decided = await deps.decide(
            approval_id=approval_id, decision=body.decision, subject=claims.subject
        )
        return _out(decided)

    @router.post("/{approval_id}/expire", dependencies=[CREATE])
    async def expire_approval(approval_id: uuid.UUID) -> ApprovalOut:
        return _out(await deps.expire(approval_id))

    return router


def _out(approval: Approval) -> ApprovalOut:
    return ApprovalOut(
        id=approval.id,
        kind=approval.kind,
        title=approval.title,
        details=dict(approval.details),
        status=approval.status,
        workflow_id=approval.workflow_id,
        created_at=approval.created_at,
        expires_at=approval.expires_at,
        decided_at=approval.decided_at,
        decided_via=approval.decided_via,
    )
