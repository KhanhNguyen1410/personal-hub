"""`/v1/notes`: markdown notes. Thin: parse, call a use case or port, shape the reply."""

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, Request, Response, status
from pydantic import BaseModel

from hub_common.auth import require_scope
from learning.adapters.http.paging import (
    DEFAULT_LIMIT,
    LimitQuery,
    decode_cursor,
    encode_cursor,
    parse_timestamp,
)
from learning.application.notes import CreateNote, UpdateNote
from learning.application.ports import NoteRepository
from learning.domain.errors import BodyTooLarge
from learning.domain.notes import BODY_MAX, Note, NoteChanges, NoteSummary

READ = Depends(require_scope("learning:read"))
WRITE = Depends(require_scope("learning:write"))

# CRLF -> LF only shrinks the text, and JSON escapes can double it, so twice the limit never
# refuses a valid note; the exact limits stay in `domain.text`.
JSON_BODY_MAX = 2 * BODY_MAX + 4096


def _limit_declared_body(request: Request) -> None:
    # WATCH: FastAPI parses the whole body before pydantic sees it, so `Field(max_length=...)` would
    # not protect memory. Only the header can refuse early; a client that lies is capped by the
    # gateway and the container memory limit.
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > JSON_BODY_MAX:
        message = f"the request body is larger than {JSON_BODY_MAX} bytes"
        raise BodyTooLarge(message)


SMALL_BODY = Depends(_limit_declared_body)


class NoteSummaryOut(BaseModel):
    id: uuid.UUID
    title: str
    version: int
    created_at: datetime
    updated_at: datetime


class NoteOut(NoteSummaryOut):
    body: str


class NotePage(BaseModel):
    items: list[NoteSummaryOut]
    next_cursor: str | None


class CreateBody(BaseModel):
    title: str
    body: str = ""


class UpdateBody(BaseModel):
    title: str
    body: str
    version: int


def _summary(note: NoteSummary) -> NoteSummaryOut:
    return NoteSummaryOut(
        id=note.id,
        title=note.title,
        version=note.version,
        created_at=note.created_at,
        updated_at=note.updated_at,
    )


def _out(note: Note) -> NoteOut:
    return NoteOut(
        id=note.id,
        title=note.title,
        body=note.body,
        version=note.version,
        created_at=note.created_at,
        updated_at=note.updated_at,
    )


def build_notes_router(
    *, notes: NoteRepository, create: CreateNote, update: UpdateNote
) -> APIRouter:
    router = APIRouter(prefix="/v1/notes", tags=["notes"])

    @router.get("", dependencies=[READ])
    async def list_notes(limit: LimitQuery = DEFAULT_LIMIT, cursor: str | None = None) -> NotePage:
        after = decode_cursor(cursor, parse_timestamp) if cursor else None
        page = await notes.list_recent(limit=limit, after=after)
        return NotePage(
            items=[_summary(note) for note in page.items],
            next_cursor=encode_cursor(page.next) if page.next else None,
        )

    @router.post("", status_code=status.HTTP_201_CREATED, dependencies=[SMALL_BODY, WRITE])
    async def create_note(body: CreateBody) -> NoteOut:
        return _out(await create(body.title, body.body))

    @router.get("/{note_id}", dependencies=[READ])
    async def get_note(note_id: uuid.UUID) -> NoteOut:
        return _out(await notes.get(note_id))

    @router.put("/{note_id}", dependencies=[SMALL_BODY, WRITE])
    async def update_note(note_id: uuid.UUID, body: UpdateBody) -> NoteOut:
        changes = NoteChanges(title=body.title, body=body.body)
        return _out(await update(note_id, changes, expected_version=body.version))

    @router.delete("/{note_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[WRITE])
    async def delete_note(note_id: uuid.UUID) -> Response:
        await notes.delete(note_id)
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    return router
