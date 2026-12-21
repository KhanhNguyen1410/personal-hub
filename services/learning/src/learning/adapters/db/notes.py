"""`NoteRepository` on Postgres."""

import uuid
from datetime import datetime

from sqlalchemy import RowMapping, delete, insert, select, tuple_, update
from sqlalchemy.ext.asyncio import AsyncEngine

from learning.adapters.db.tables import notes
from learning.application.paging import Keyset, Page, to_page
from learning.domain.errors import NoteNotFound, VersionConflict
from learning.domain.notes import Note, NoteChanges, NoteSummary

SUMMARY_COLUMNS = (
    notes.c.id,
    notes.c.title,
    notes.c.version,
    notes.c.created_at,
    notes.c.updated_at,
)


def _to_note(row: RowMapping) -> Note:
    return Note(
        id=row["id"],
        title=row["title"],
        body=row["body"],
        version=row["version"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _to_summary(row: RowMapping) -> NoteSummary:
    return NoteSummary(
        id=row["id"],
        title=row["title"],
        version=row["version"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


class SqlNoteRepository:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def list_recent(self, *, limit: int, after: Keyset[datetime] | None) -> Page[NoteSummary]:
        # LEARN: so sánh hàng (updated_at, id) khớp đúng thứ tự index; id phá hoà khi nhiều note
        # cùng một updated_at, nếu không trang sau sẽ mất hoặc lặp dòng.
        statement = select(*SUMMARY_COLUMNS)
        if after is not None:
            statement = statement.where(
                tuple_(notes.c.updated_at, notes.c.id) < tuple_(after.key, after.id)
            )
        statement = statement.order_by(notes.c.updated_at.desc(), notes.c.id.desc()).limit(
            limit + 1
        )
        async with self._engine.connect() as conn:
            rows = (await conn.execute(statement)).mappings().all()
        return to_page(
            [_to_summary(row) for row in rows],
            limit=limit,
            keyset=lambda note: Keyset(key=note.updated_at, id=note.id),
        )

    async def get(self, note_id: uuid.UUID) -> Note:
        async with self._engine.connect() as conn:
            result = await conn.execute(select(notes).where(notes.c.id == note_id))
            row = result.mappings().first()
        if row is None:
            raise NoteNotFound(str(note_id))
        return _to_note(row)

    async def add(self, title: str, body: str, *, now: datetime) -> Note:
        async with self._engine.begin() as conn:
            row = (
                (
                    await conn.execute(
                        insert(notes)
                        .values(
                            id=uuid.uuid4(), title=title, body=body, created_at=now, updated_at=now
                        )
                        .returning(*notes.c)
                    )
                )
                .mappings()
                .one()
            )
        return _to_note(row)

    async def update(
        self, note_id: uuid.UUID, changes: NoteChanges, *, expected_version: int, now: datetime
    ) -> Note:
        # JAVA≈: @Version của JPA: một câu UPDATE có điều kiện, 0 dòng nghĩa là lệch version.
        statement = (
            update(notes)
            .where(notes.c.id == note_id, notes.c.version == expected_version)
            .values(
                title=changes.title,
                body=changes.body,
                version=notes.c.version + 1,
                updated_at=now,
            )
            .returning(*notes.c)
        )
        async with self._engine.begin() as conn:
            row = (await conn.execute(statement)).mappings().first()
            if row is not None:
                return _to_note(row)
            exists = await conn.scalar(select(notes.c.id).where(notes.c.id == note_id))
        if exists is None:
            raise NoteNotFound(str(note_id))
        raise VersionConflict(str(note_id))

    async def delete(self, note_id: uuid.UUID) -> None:
        async with self._engine.begin() as conn:
            deleted = await conn.scalar(
                delete(notes).where(notes.c.id == note_id).returning(notes.c.id)
            )
        if deleted is None:
            raise NoteNotFound(str(note_id))
