"""`TaskRepository` on Postgres."""

import uuid
from collections.abc import Sequence
from datetime import date, datetime
from typing import Final

from sqlalchemy import RowMapping, delete, func, insert, select, text, tuple_, update
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from learning.adapters.db.tables import tasks
from learning.application.paging import Keyset, Page, to_page
from learning.domain.errors import AnchorNotInColumn, TaskNotFound, VersionConflict
from learning.domain.ordering import GAP, position_between
from learning.domain.planning import TaskRef
from learning.domain.tasks import NewTask, Task, TaskChanges, TaskStatus

# One lock for every change of card order. A single user needs no finer one.
TASK_ORDER_LOCK: Final = 7_201_912_001


def _to_task(row: RowMapping) -> Task:
    return Task(
        id=row["id"],
        title=row["title"],
        description=row["description"],
        status=TaskStatus(row["status"]),
        position=row["position"],
        due_date=row["due_date"],
        version=row["version"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


async def _lock_order(conn: AsyncConnection) -> None:
    # LEARN: advisory lock theo transaction: mọi thay đổi thứ tự xếp hàng tuần tự, nên hai lần kéo
    # đồng thời không thể cùng chọn một vị trí. Tự nhả khi commit hoặc rollback.
    await conn.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": TASK_ORDER_LOCK})


class SqlTaskRepository:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def list_column(
        self, status: TaskStatus, *, limit: int, after: Keyset[int] | None
    ) -> Page[Task]:
        statement = select(tasks).where(tasks.c.status == status.value)
        if after is not None:
            statement = statement.where(
                tuple_(tasks.c.position, tasks.c.id) > tuple_(after.key, after.id)
            )
        statement = statement.order_by(tasks.c.position, tasks.c.id).limit(limit + 1)
        async with self._engine.connect() as conn:
            rows = (await conn.execute(statement)).mappings().all()
        return to_page(
            [_to_task(row) for row in rows],
            limit=limit,
            keyset=lambda task: Keyset(key=task.position, id=task.id),
        )

    async def get(self, task_id: uuid.UUID) -> Task:
        async with self._engine.connect() as conn:
            row = (
                (await conn.execute(select(tasks).where(tasks.c.id == task_id))).mappings().first()
            )
        if row is None:
            raise TaskNotFound(str(task_id))
        return _to_task(row)

    async def add_on_top(self, task: NewTask, *, now: datetime) -> Task:
        async with self._engine.begin() as conn:
            await _lock_order(conn)
            lowest = await _lowest_position(conn, task.status, exclude=None)
            row = (
                (
                    await conn.execute(
                        insert(tasks)
                        .values(
                            id=uuid.uuid4(),
                            title=task.title,
                            description=task.description,
                            status=task.status.value,
                            position=position_between(None, lowest),
                            due_date=task.due_date,
                            created_at=now,
                            updated_at=now,
                        )
                        .returning(*tasks.c)
                    )
                )
                .mappings()
                .one()
            )
        return _to_task(row)

    async def update(
        self, task_id: uuid.UUID, changes: TaskChanges, *, expected_version: int, now: datetime
    ) -> Task:
        # JAVA≈: @Version của JPA, nhưng là một câu UPDATE có điều kiện thay vì exception khi flush.
        statement = (
            update(tasks)
            .where(tasks.c.id == task_id, tasks.c.version == expected_version)
            .values(
                title=changes.title,
                description=changes.description,
                due_date=changes.due_date,
                version=tasks.c.version + 1,
                updated_at=now,
            )
            .returning(*tasks.c)
        )
        async with self._engine.begin() as conn:
            row = (await conn.execute(statement)).mappings().first()
            if row is not None:
                return _to_task(row)
            exists = await conn.scalar(select(tasks.c.id).where(tasks.c.id == task_id))
        if exists is None:
            raise TaskNotFound(str(task_id))
        raise VersionConflict(str(task_id))

    async def move(
        self, task_id: uuid.UUID, *, to: TaskStatus, after_id: uuid.UUID | None, now: datetime
    ) -> Task:
        async with self._engine.begin() as conn:
            await _lock_order(conn)
            if await conn.scalar(select(tasks.c.id).where(tasks.c.id == task_id)) is None:
                raise TaskNotFound(str(task_id))
            position = await _slot(conn, task_id, to, after_id)
            if position is None:
                await _renumber(conn, to)
                position = await _slot(conn, task_id, to, after_id)
            row = (
                (
                    await conn.execute(
                        update(tasks)
                        .where(tasks.c.id == task_id)
                        .values(status=to.value, position=position, updated_at=now)
                        .returning(*tasks.c)
                    )
                )
                .mappings()
                .one()
            )
        return _to_task(row)

    async def delete(self, task_id: uuid.UUID) -> None:
        async with self._engine.begin() as conn:
            # WATCH: cùng khoá với `move`, nếu không DELETE chen giữa bước kiểm tồn tại và UPDATE
            # của `move` làm UPDATE khớp 0 dòng (READ COMMITTED) và client nhận 500 thay vì 404.
            await _lock_order(conn)
            deleted = await conn.scalar(
                delete(tasks).where(tasks.c.id == task_id).returning(tasks.c.id)
            )
        if deleted is None:
            raise TaskNotFound(str(task_id))

    async def list_due(self, *, on_or_before: date) -> list[TaskRef]:
        statement = (
            select(tasks.c.id, tasks.c.title, tasks.c.due_date)
            .where(
                tasks.c.due_date <= on_or_before,
                tasks.c.status != TaskStatus.DONE.value,
            )
            .order_by(tasks.c.due_date, tasks.c.position, tasks.c.id)
        )
        async with self._engine.connect() as conn:
            rows = (await conn.execute(statement)).mappings().all()
        return [TaskRef(id=row["id"], title=row["title"], due_date=row["due_date"]) for row in rows]

    async def reschedule(self, task_ids: Sequence[uuid.UUID], *, to: date, now: datetime) -> int:
        if not task_ids:
            return 0
        statement = (
            update(tasks)
            .where(
                tasks.c.id.in_(task_ids),
                tasks.c.due_date < to,
                tasks.c.status != TaskStatus.DONE.value,
            )
            # Bumps the version: a form open on one of these tasks must not save over the date.
            .values(due_date=to, version=tasks.c.version + 1, updated_at=now)
            .returning(tasks.c.id)
        )
        async with self._engine.begin() as conn:
            return len((await conn.execute(statement)).all())


async def _lowest_position(
    conn: AsyncConnection, status: TaskStatus, *, exclude: uuid.UUID | None
) -> int | None:
    statement = select(func.min(tasks.c.position)).where(tasks.c.status == status.value)
    if exclude is not None:
        statement = statement.where(tasks.c.id != exclude)
    lowest: int | None = await conn.scalar(statement)
    return lowest


async def _slot(
    conn: AsyncConnection, task_id: uuid.UUID, to: TaskStatus, after_id: uuid.UUID | None
) -> int | None:
    """The position right after `after_id` in column `to`, ignoring the card being moved."""
    if after_id is None:
        return position_between(None, await _lowest_position(conn, to, exclude=task_id))
    anchor = (
        await conn.execute(
            select(tasks.c.position).where(
                tasks.c.id == after_id, tasks.c.status == to.value, tasks.c.id != task_id
            )
        )
    ).scalar_one_or_none()
    if anchor is None:
        raise AnchorNotInColumn(str(after_id))
    below = await conn.scalar(
        select(func.min(tasks.c.position)).where(
            tasks.c.status == to.value, tasks.c.id != task_id, tasks.c.position > anchor
        )
    )
    return position_between(anchor, below)


async def _renumber(conn: AsyncConnection, status: TaskStatus) -> None:
    """Spread the whole column out again, `GAP` apart, keeping the order."""
    await conn.execute(
        text(
            "UPDATE learning.tasks AS t SET position = numbered.rank * :gap "
            "FROM (SELECT id, row_number() OVER (ORDER BY position, id) AS rank "
            "FROM learning.tasks WHERE status = :status) AS numbered "
            "WHERE t.id = numbered.id"
        ),
        {"gap": GAP, "status": status.value},
    )
