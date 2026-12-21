"""`/v1/tasks`: the kanban API. Thin: parse, call a use case or port, shape the reply."""

import uuid
from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status
from pydantic import BaseModel

from hub_common.auth import require_scope
from learning.adapters.http.paging import (
    DEFAULT_LIMIT,
    LimitQuery,
    decode_cursor,
    encode_cursor,
    parse_position,
)
from learning.application.ports import Clock, TaskRepository
from learning.application.tasks import CreateTask, UpdateTask
from learning.domain.errors import InvalidMove
from learning.domain.tasks import NewTask, Task, TaskChanges, TaskStatus

READ = Depends(require_scope("learning:read"))
WRITE = Depends(require_scope("learning:write"))


class TaskOut(BaseModel):
    # WATCH: không có `position`: nó là chi tiết của việc xếp thẻ, client chỉ cần thứ tự trả về.
    id: uuid.UUID
    title: str
    description: str
    status: TaskStatus
    due_date: date | None
    version: int
    created_at: datetime
    updated_at: datetime


class TaskPage(BaseModel):
    items: list[TaskOut]
    next_cursor: str | None


class CreateBody(BaseModel):
    title: str
    description: str = ""
    due_date: date | None = None
    status: TaskStatus = TaskStatus.TODO


class UpdateBody(BaseModel):
    title: str
    description: str
    due_date: date | None
    version: int


class MoveBody(BaseModel):
    status: TaskStatus
    after_id: uuid.UUID | None


def _out(task: Task) -> TaskOut:
    return TaskOut(
        id=task.id,
        title=task.title,
        description=task.description,
        status=task.status,
        due_date=task.due_date,
        version=task.version,
        created_at=task.created_at,
        updated_at=task.updated_at,
    )


def build_tasks_router(
    *, tasks: TaskRepository, create: CreateTask, update: UpdateTask, clock: Clock
) -> APIRouter:
    router = APIRouter(prefix="/v1/tasks", tags=["tasks"])

    @router.get("", dependencies=[READ])
    async def list_tasks(
        column: Annotated[TaskStatus, Query(alias="status")],
        limit: LimitQuery = DEFAULT_LIMIT,
        cursor: str | None = None,
    ) -> TaskPage:
        after = decode_cursor(cursor, parse_position) if cursor else None
        page = await tasks.list_column(column, limit=limit, after=after)
        return TaskPage(
            items=[_out(task) for task in page.items],
            next_cursor=encode_cursor(page.next) if page.next else None,
        )

    @router.post("", status_code=status.HTTP_201_CREATED, dependencies=[WRITE])
    async def create_task(body: CreateBody) -> TaskOut:
        new = NewTask(
            title=body.title,
            description=body.description,
            due_date=body.due_date,
            status=body.status,
        )
        return _out(await create(new))

    @router.get("/{task_id}", dependencies=[READ])
    async def get_task(task_id: uuid.UUID) -> TaskOut:
        return _out(await tasks.get(task_id))

    @router.put("/{task_id}", dependencies=[WRITE])
    async def update_task(task_id: uuid.UUID, body: UpdateBody) -> TaskOut:
        changes = TaskChanges(
            title=body.title, description=body.description, due_date=body.due_date
        )
        return _out(await update(task_id, changes, expected_version=body.version))

    @router.post("/{task_id}/move", dependencies=[WRITE])
    async def move_task(task_id: uuid.UUID, body: MoveBody) -> TaskOut:
        if body.after_id == task_id:
            message = "a card cannot be placed after itself"
            raise InvalidMove(message)
        moved = await tasks.move(task_id, to=body.status, after_id=body.after_id, now=clock())
        return _out(moved)

    @router.delete("/{task_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[WRITE])
    async def delete_task(task_id: uuid.UUID) -> Response:
        await tasks.delete(task_id)
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    return router
