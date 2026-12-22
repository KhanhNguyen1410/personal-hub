"""Ports of `learning`: what the use cases need from the outside world."""

import uuid
from collections.abc import AsyncIterator, Callable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Protocol

from learning.application.paging import Keyset, Page
from learning.domain.documents import Document
from learning.domain.notes import Note, NoteChanges, NoteSummary
from learning.domain.planning import TaskRef
from learning.domain.tasks import NewTask, Task, TaskChanges, TaskStatus

Clock = Callable[[], datetime]


class TaskRepository(Protocol):
    async def list_column(
        self, status: TaskStatus, *, limit: int, after: Keyset[int] | None
    ) -> Page[Task]: ...

    async def get(self, task_id: uuid.UUID) -> Task:
        """Raises TaskNotFound."""
        ...

    async def add_on_top(self, task: NewTask, *, now: datetime) -> Task: ...

    async def update(
        self, task_id: uuid.UUID, changes: TaskChanges, *, expected_version: int, now: datetime
    ) -> Task:
        """Raises TaskNotFound, VersionConflict."""
        ...

    async def move(
        self, task_id: uuid.UUID, *, to: TaskStatus, after_id: uuid.UUID | None, now: datetime
    ) -> Task:
        """Put the card in column `to`, right after `after_id` (None: at the top).

        WATCH: không tăng `version`: kéo thẻ không được làm hỏng form đang sửa ở tab khác.
        Raises TaskNotFound, AnchorNotInColumn.
        """
        ...

    async def delete(self, task_id: uuid.UUID) -> None:
        """Raises TaskNotFound."""
        ...

    async def list_due(self, *, on_or_before: date) -> list[TaskRef]:
        """Tasks not done whose due date is on or before the day, oldest due date first."""
        ...

    async def reschedule(self, task_ids: Sequence[uuid.UUID], *, to: date, now: datetime) -> int:
        """Set `due_date = to` on those still due before `to` and not done; return how many.

        WATCH: điều kiện nằm trong câu UPDATE, không đọc trước: task được làm xong hoặc dời tay
        giữa lúc duyệt và lúc áp dụng thì không bị đổi.
        """
        ...


class NoteRepository(Protocol):
    async def list_recent(self, *, limit: int, after: Keyset[datetime] | None) -> Page[NoteSummary]:
        """Newest edit first; the body is not loaded."""
        ...

    async def get(self, note_id: uuid.UUID) -> Note:
        """Raises NoteNotFound."""
        ...

    async def add(self, title: str, body: str, *, now: datetime) -> Note: ...

    async def update(
        self, note_id: uuid.UUID, changes: NoteChanges, *, expected_version: int, now: datetime
    ) -> Note:
        """Raises NoteNotFound, VersionConflict."""
        ...

    async def delete(self, note_id: uuid.UUID) -> None:
        """Raises NoteNotFound."""
        ...


@dataclass(frozen=True, slots=True, kw_only=True)
class StoredFile:
    size_bytes: int
    sha256: str  # hex, computed while writing


class Storage(Protocol):
    """Where the bytes of documents live. Keys are opaque ids, never file names."""

    async def save(self, key: str, chunks: AsyncIterator[bytes], *, max_bytes: int) -> StoredFile:
        """Write the stream; leave nothing behind if it fails or is cancelled.

        Raises DocumentTooLarge.
        """
        ...

    async def open(self, key: str) -> AsyncIterator[bytes]:
        """Raises StoredFileMissing right at the `await`, before the first byte."""
        ...

    async def delete(self, key: str) -> None:
        """A file that is not there is fine."""
        ...


class DocumentRepository(Protocol):
    async def list_recent(
        self, *, limit: int, after: Keyset[datetime] | None
    ) -> Page[Document]: ...

    async def get(self, document_id: uuid.UUID) -> Document:
        """Raises DocumentNotFound."""
        ...

    async def add(self, document: Document) -> None: ...

    async def rename(self, document_id: uuid.UUID, name: str, content_type: str) -> Document:
        """Raises DocumentNotFound."""
        ...

    async def delete(self, document_id: uuid.UUID) -> None:
        """Raises DocumentNotFound."""
        ...
