"""The task use cases: they clean text, then hand over to the repository."""

import uuid
from datetime import date

import pytest
from learning_fakes import FakeTasks, clock

from learning.application.tasks import CreateTask, UpdateTask
from learning.domain.errors import InvalidText
from learning.domain.tasks import NewTask, TaskChanges, TaskStatus

TASK_ID = uuid.UUID(int=1)
DUE = date(2026, 12, 31)


async def test_create_cleans_title_and_description_before_saving() -> None:
    tasks = FakeTasks()
    new = NewTask(title="  Học  ", description="a\r\nb", due_date=DUE, status=TaskStatus.DOING)

    await CreateTask(tasks=tasks, clock=clock)(new)

    assert tasks.added == [
        NewTask(title="Học", description="a\nb", due_date=DUE, status=TaskStatus.DOING)
    ]


async def test_create_with_a_blank_title_saves_nothing() -> None:
    tasks = FakeTasks()
    new = NewTask(title="   ", description="", due_date=None, status=TaskStatus.TODO)

    with pytest.raises(InvalidText):
        await CreateTask(tasks=tasks, clock=clock)(new)

    assert tasks.added == []


async def test_update_cleans_text_and_passes_the_expected_version() -> None:
    tasks = FakeTasks()
    changes = TaskChanges(title=" Mới ", description="x\r\ny", due_date=None)

    await UpdateTask(tasks=tasks, clock=clock)(TASK_ID, changes, expected_version=3)

    assert tasks.updated == [
        (TASK_ID, TaskChanges(title="Mới", description="x\ny", due_date=None), 3)
    ]


async def test_update_with_a_nul_in_the_description_saves_nothing() -> None:
    tasks = FakeTasks()
    changes = TaskChanges(title="ok", description="a\x00b", due_date=None)

    with pytest.raises(InvalidText):
        await UpdateTask(tasks=tasks, clock=clock)(TASK_ID, changes, expected_version=1)

    assert tasks.updated == []
