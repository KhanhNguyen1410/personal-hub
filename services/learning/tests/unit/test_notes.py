"""The note use cases: they clean text, then hand over to the repository."""

import uuid

import pytest
from learning_fakes import FakeNotes, clock

from learning.application.notes import CreateNote, UpdateNote
from learning.domain.errors import InvalidText
from learning.domain.notes import BODY_MAX, NoteChanges

NOTE_ID = uuid.UUID(int=1)


async def test_create_trims_the_title_and_normalises_line_breaks_in_the_body() -> None:
    notes = FakeNotes()

    await CreateNote(notes=notes, clock=clock)("  Ghi chú  ", "a\r\nb")

    assert notes.added == [("Ghi chú", "a\nb")]


async def test_create_keeps_code_fences_and_emoji_in_the_body_verbatim() -> None:
    notes = FakeNotes()
    body = "```java\nint x = 1;  \n```\n🚀 Học\ttab"

    await CreateNote(notes=notes, clock=clock)("t", body)

    assert notes.added == [("t", body)]


async def test_body_keeps_leading_and_trailing_whitespace() -> None:
    notes = FakeNotes()
    body = "\n\n  indented first line\nlast line  \n\n"

    await CreateNote(notes=notes, clock=clock)("t", body)

    assert notes.added == [("t", body)]


@pytest.mark.parametrize("title", ["", "   ", "a\x00b", "x" * 201])
async def test_create_with_a_bad_title_saves_nothing(title: str) -> None:
    notes = FakeNotes()

    with pytest.raises(InvalidText):
        await CreateNote(notes=notes, clock=clock)(title, "")

    assert notes.added == []


@pytest.mark.parametrize("body", ["a\x00b", "x" * (BODY_MAX + 1)])
async def test_create_with_a_bad_body_saves_nothing(body: str) -> None:
    notes = FakeNotes()

    with pytest.raises(InvalidText):
        await CreateNote(notes=notes, clock=clock)("ok", body)

    assert notes.added == []


async def test_body_of_exactly_the_limit_is_accepted() -> None:
    notes = FakeNotes()

    await CreateNote(notes=notes, clock=clock)("ok", "x" * BODY_MAX)

    assert len(notes.added) == 1


async def test_update_cleans_text_and_passes_the_expected_version() -> None:
    notes = FakeNotes()

    await UpdateNote(notes=notes, clock=clock)(
        NOTE_ID, NoteChanges(title=" Mới ", body="x\r\ny"), expected_version=3
    )

    assert notes.updated == [(NOTE_ID, NoteChanges(title="Mới", body="x\ny"), 3)]


async def test_update_with_a_nul_in_the_body_saves_nothing() -> None:
    notes = FakeNotes()

    with pytest.raises(InvalidText):
        await UpdateNote(notes=notes, clock=clock)(
            NOTE_ID, NoteChanges(title="ok", body="\x00"), expected_version=1
        )

    assert notes.updated == []
