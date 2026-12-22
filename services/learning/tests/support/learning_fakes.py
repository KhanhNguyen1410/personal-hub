"""In-memory fakes of the `learning` ports, so use cases are tested without Postgres."""

import asyncio
import hashlib
import uuid
from collections.abc import AsyncIterator, Sequence
from dataclasses import replace
from datetime import UTC, date, datetime

from learning.application.paging import Keyset, Page
from learning.application.ports import StoredFile
from learning.domain.documents import Document
from learning.domain.errors import DocumentNotFound, DocumentTooLarge
from learning.domain.notes import Note, NoteChanges, NoteSummary
from learning.domain.planning import TaskRef
from learning.domain.tasks import NewTask, Task, TaskChanges, TaskStatus

NOW = datetime(2026, 12, 19, 9, 0, tzinfo=UTC)


def clock() -> datetime:
    return NOW


class FakeTasks:
    """Records what the use cases hand to the repository."""

    def __init__(self) -> None:
        self.added: list[NewTask] = []
        self.updated: list[tuple[uuid.UUID, TaskChanges, int]] = []
        self.due: list[TaskRef] = []
        self.due_asked: list[date] = []
        self.rescheduled: list[tuple[tuple[uuid.UUID, ...], date, datetime]] = []

    async def list_column(
        self, status: TaskStatus, *, limit: int, after: Keyset[int] | None
    ) -> Page[Task]:
        raise NotImplementedError

    async def get(self, task_id: uuid.UUID) -> Task:
        raise NotImplementedError

    async def add_on_top(self, task: NewTask, *, now: datetime) -> Task:
        self.added.append(task)
        return _task(task, task.status, now)

    async def update(
        self, task_id: uuid.UUID, changes: TaskChanges, *, expected_version: int, now: datetime
    ) -> Task:
        self.updated.append((task_id, changes, expected_version))
        return _task(changes, TaskStatus.TODO, now)

    async def move(
        self, task_id: uuid.UUID, *, to: TaskStatus, after_id: uuid.UUID | None, now: datetime
    ) -> Task:
        raise NotImplementedError

    async def delete(self, task_id: uuid.UUID) -> None:
        raise NotImplementedError

    async def list_due(self, *, on_or_before: date) -> list[TaskRef]:
        self.due_asked.append(on_or_before)
        return self.due

    async def reschedule(self, task_ids: Sequence[uuid.UUID], *, to: date, now: datetime) -> int:
        self.rescheduled.append((tuple(task_ids), to, now))
        return len(task_ids)


def _task(source: NewTask | TaskChanges, status: TaskStatus, now: datetime) -> Task:
    return Task(
        id=uuid.UUID(int=1),
        title=source.title,
        description=source.description,
        status=status,
        position=0,
        due_date=source.due_date,
        version=1,
        created_at=now,
        updated_at=now,
    )


class FakeNotes:
    """Records what the use cases hand to the repository."""

    def __init__(self) -> None:
        self.added: list[tuple[str, str]] = []
        self.updated: list[tuple[uuid.UUID, NoteChanges, int]] = []

    async def list_recent(self, *, limit: int, after: Keyset[datetime] | None) -> Page[NoteSummary]:
        raise NotImplementedError

    async def get(self, note_id: uuid.UUID) -> Note:
        raise NotImplementedError

    async def add(self, title: str, body: str, *, now: datetime) -> Note:
        self.added.append((title, body))
        return _note(title, body, now)

    async def update(
        self, note_id: uuid.UUID, changes: NoteChanges, *, expected_version: int, now: datetime
    ) -> Note:
        self.updated.append((note_id, changes, expected_version))
        return _note(changes.title, changes.body, now)

    async def delete(self, note_id: uuid.UUID) -> None:
        raise NotImplementedError


def _note(title: str, body: str, now: datetime) -> Note:
    return Note(
        id=uuid.UUID(int=1), title=title, body=body, version=1, created_at=now, updated_at=now
    )


async def stream(*parts: bytes) -> AsyncIterator[bytes]:
    for part in parts:
        yield part


class FakeDocuments:
    """Documents in a dict; `fail_add` simulates the database going down."""

    def __init__(
        self,
        *,
        fail_add: bool = False,
        commit_then_fail: bool = False,
        fail_get: bool = False,
        hang_add: asyncio.Event | None = None,
    ) -> None:
        self.rows: dict[uuid.UUID, Document] = {}
        self._fail_add = fail_add
        # The row is saved, yet the caller still sees an error (connection lost during COMMIT).
        self._commit_then_fail = commit_then_fail
        self._fail_get = fail_get
        self._hang_add = hang_add  # set when `add` starts; then `add` never returns

    async def list_recent(self, *, limit: int, after: Keyset[datetime] | None) -> Page[Document]:
        raise NotImplementedError

    async def get(self, document_id: uuid.UUID) -> Document:
        if self._fail_get:
            message = "database is down"
            raise RuntimeError(message)
        try:
            return self.rows[document_id]
        except KeyError as err:
            raise DocumentNotFound(str(document_id)) from err

    async def add(self, document: Document) -> None:
        if self._hang_add is not None:
            self._hang_add.set()
            await asyncio.sleep(60)
        if self._commit_then_fail:
            self.rows[document.id] = document
            message = "connection lost during commit"
            raise ConnectionResetError(message)
        if self._fail_add:
            message = "database is down"
            raise RuntimeError(message)
        self.rows[document.id] = document

    async def rename(self, document_id: uuid.UUID, name: str, content_type: str) -> Document:
        renamed = replace(await self.get(document_id), name=name, content_type=content_type)
        self.rows[document_id] = renamed
        return renamed

    async def delete(self, document_id: uuid.UUID) -> None:
        await self.get(document_id)
        del self.rows[document_id]


class FakeStorage:
    """Files in a dict, with the same size rule as the real storage."""

    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}

    async def save(self, key: str, chunks: AsyncIterator[bytes], *, max_bytes: int) -> StoredFile:
        data = b""
        async for chunk in chunks:
            data += chunk
            if len(data) > max_bytes:
                message = "too large"
                raise DocumentTooLarge(message)
        self.files[key] = data
        return StoredFile(size_bytes=len(data), sha256=hashlib.sha256(data).hexdigest())

    async def open(self, key: str) -> AsyncIterator[bytes]:
        return stream(self.files[key])

    async def delete(self, key: str) -> None:
        self.files.pop(key, None)


class FailingStorageDelete(FakeStorage):
    def __init__(self, error: Exception | None = None) -> None:
        super().__init__()
        self._error = error or OSError("disk on fire")

    async def delete(self, key: str) -> None:
        del key  # any key fails the same way
        raise self._error
