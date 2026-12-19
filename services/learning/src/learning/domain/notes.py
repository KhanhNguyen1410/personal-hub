"""A markdown note."""

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Final

BODY_MAX: Final = 200_000


@dataclass(frozen=True, slots=True, kw_only=True)
class Note:
    id: uuid.UUID
    title: str
    body: str
    version: int
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True, kw_only=True)
class NoteSummary:
    """A note without its body: lists must stay light however long the notes are."""

    id: uuid.UUID
    title: str
    version: int
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True, kw_only=True)
class NoteChanges:
    title: str
    body: str
