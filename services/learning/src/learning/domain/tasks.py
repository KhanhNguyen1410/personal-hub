"""A kanban task."""

import uuid
from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum


class TaskStatus(StrEnum):
    TODO = "todo"
    DOING = "doing"
    DONE = "done"


@dataclass(frozen=True, slots=True, kw_only=True)
class Task:
    id: uuid.UUID
    title: str
    description: str
    status: TaskStatus
    position: int
    due_date: date | None
    version: int
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True, kw_only=True)
class NewTask:
    title: str
    description: str
    due_date: date | None
    status: TaskStatus


@dataclass(frozen=True, slots=True, kw_only=True)
class TaskChanges:
    title: str
    description: str
    due_date: date | None
