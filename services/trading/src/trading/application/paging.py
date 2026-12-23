"""Keyset paging: the page of rows and where to continue from.

LEARN: keyset (nhớ dòng cuối) thay cho OFFSET: thêm dòng giữa hai lần gọi không làm trang sau lặp
hay mất dòng.
"""

import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True, slots=True, kw_only=True)
class Keyset:
    created_at: datetime
    id: uuid.UUID


@dataclass(frozen=True, slots=True, kw_only=True)
class Page[T]:
    items: tuple[T, ...]
    next: Keyset | None


def to_page[T](rows: Sequence[T], *, limit: int, keyset: Callable[[T], Keyset]) -> Page[T]:
    """Cut `rows` (at most `limit + 1`; the extra one only says another page exists) to `limit`."""
    items = tuple(rows[:limit])
    return Page(items=items, next=keyset(items[-1]) if len(rows) > limit else None)
