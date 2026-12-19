"""Writing notes: clean the text, then hand over to the repository."""

import uuid
from dataclasses import dataclass

from learning.application.ports import Clock, NoteRepository
from learning.domain.notes import BODY_MAX, Note, NoteChanges
from learning.domain.text import TITLE_MAX, clean_line, clean_markdown


def _clean(changes: NoteChanges) -> NoteChanges:
    return NoteChanges(
        title=clean_line(changes.title, field="title", max_length=TITLE_MAX),
        body=clean_markdown(changes.body, field="body", max_length=BODY_MAX),
    )


@dataclass(frozen=True, slots=True, kw_only=True)
class CreateNote:
    notes: NoteRepository
    clock: Clock

    async def __call__(self, title: str, body: str) -> Note:
        cleaned = _clean(NoteChanges(title=title, body=body))
        return await self.notes.add(cleaned.title, cleaned.body, now=self.clock())


@dataclass(frozen=True, slots=True, kw_only=True)
class UpdateNote:
    notes: NoteRepository
    clock: Clock

    async def __call__(
        self, note_id: uuid.UUID, changes: NoteChanges, *, expected_version: int
    ) -> Note:
        return await self.notes.update(
            note_id, _clean(changes), expected_version=expected_version, now=self.clock()
        )
