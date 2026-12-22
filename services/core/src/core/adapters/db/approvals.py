"""`ApprovalRepository` on Postgres. Every state change is one atomic `UPDATE ... RETURNING`."""

import uuid
from datetime import datetime

from sqlalchemy import RowMapping, insert, select, tuple_, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncEngine

from core.adapters.db.tables import approvals, audit_log
from core.domain.approvals import (
    Approval,
    ApprovalStatus,
    DecisionChannel,
    DecisionRecord,
    NewApproval,
)
from hub_common.web import request_id_var


def to_approval(row: RowMapping) -> Approval:
    via = row["decided_via"]
    return Approval(
        id=row["id"],
        kind=row["kind"],
        title=row["title"],
        details=row["details"],
        status=ApprovalStatus(row["status"]),
        workflow_id=row["workflow_id"],
        idempotency_key=row["idempotency_key"],
        created_at=row["created_at"],
        expires_at=row["expires_at"],
        decided_at=row["decided_at"],
        decided_via=DecisionChannel(via) if via else None,
    )


class SqlApprovalRepository:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def add(self, item: NewApproval, *, now: datetime) -> tuple[Approval, bool]:
        # LEARN: ON CONFLICT DO NOTHING RETURNING trả 0 dòng khi key đã có; khi đó đọc bản cũ.
        # Activity của workflow được thử lại thì vẫn chỉ một approval.
        statement = (
            pg_insert(approvals)
            .values(
                id=uuid.uuid4(),
                kind=item.kind,
                title=item.title,
                details=dict(item.details),
                status=ApprovalStatus.PENDING.value,
                workflow_id=item.workflow_id,
                idempotency_key=item.idempotency_key,
                created_at=now,
                expires_at=now + item.ttl,
            )
            .on_conflict_do_nothing(index_elements=[approvals.c.idempotency_key])
            .returning(approvals)
        )
        async with self._engine.begin() as conn:
            row = (await conn.execute(statement)).mappings().first()
            if row is not None:
                return to_approval(row), True
            existing = select(approvals).where(approvals.c.idempotency_key == item.idempotency_key)
            return to_approval((await conn.execute(existing)).mappings().one()), False

    async def get(self, approval_id: uuid.UUID) -> Approval | None:
        async with self._engine.connect() as conn:
            row = (
                (await conn.execute(select(approvals).where(approvals.c.id == approval_id)))
                .mappings()
                .first()
            )
        return to_approval(row) if row else None

    async def list_recent(
        self,
        *,
        status: ApprovalStatus | None,
        limit: int,
        after: tuple[datetime, uuid.UUID] | None,
    ) -> list[Approval]:
        statement = select(approvals)
        if status is not None:
            statement = statement.where(approvals.c.status == status.value)
        if after is not None:
            statement = statement.where(
                tuple_(approvals.c.created_at, approvals.c.id) < tuple_(*after)
            )
        statement = statement.order_by(approvals.c.created_at.desc(), approvals.c.id.desc()).limit(
            limit
        )
        async with self._engine.connect() as conn:
            rows = (await conn.execute(statement)).mappings().all()
        return [to_approval(row) for row in rows]

    async def decide(
        self,
        approval_id: uuid.UUID,
        record: DecisionRecord,
        *,
        now: datetime,
    ) -> Approval | None:
        # WATCH: điều kiện nằm trong WHERE của MỘT câu UPDATE: Postgres khoá dòng, request thứ hai
        # đợi rồi đánh giá lại WHERE trên bản đã đổi → 0 dòng. SELECT rồi UPDATE cho cả hai thắng.
        statement = (
            update(approvals)
            .where(
                approvals.c.id == approval_id,
                approvals.c.status == ApprovalStatus.PENDING.value,
                approvals.c.expires_at > now,
            )
            .values(status=record.status.value, decided_at=now, decided_via=record.channel.value)
            .returning(approvals)
        )
        # JAVA≈: @Transactional bọc cả UPDATE và INSERT audit: một trong hai lỗi thì cả hai huỷ.
        async with self._engine.begin() as conn:
            row = (await conn.execute(statement)).mappings().first()
            if row is None:
                return None
            await conn.execute(
                insert(audit_log).values(
                    occurred_at=now,
                    action="approval_decided",
                    actor=record.actor,
                    request_id=request_id_var.get(),
                    details={
                        "approval_id": str(approval_id),
                        "status": record.status.value,
                        "channel": record.channel.value,
                    },
                )
            )
        return to_approval(row)

    async def expire(self, approval_id: uuid.UUID, *, now: datetime) -> Approval | None:
        statement = (
            update(approvals)
            .where(
                approvals.c.id == approval_id,
                approvals.c.status == ApprovalStatus.PENDING.value,
            )
            .values(status=ApprovalStatus.EXPIRED.value, decided_at=now)
            .returning(approvals)
        )
        async with self._engine.begin() as conn:
            row = (await conn.execute(statement)).mappings().first()
        if row is not None:
            return to_approval(row)
        # 0 rows: already decided or expired (the winner of the race), or unknown.
        return await self.get(approval_id)
