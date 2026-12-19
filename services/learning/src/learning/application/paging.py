"""Keyset paging: the page of rows and the position to continue from.

LEARN: keyset (nhớ dòng cuối) thay cho OFFSET: thêm hoặc xoá dòng giữa hai lần gọi không làm trang
sau bị lặp hay mất dòng, và không phải đếm bỏ qua N dòng.
"""

import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True, slots=True, kw_only=True)
class Keyset[K]:
    key: K
    id: uuid.UUID


type AnyKeyset = Keyset[int] | Keyset[datetime]


@dataclass(frozen=True, slots=True, kw_only=True)
class Page[T]:
    items: tuple[T, ...]
    next: AnyKeyset | None


def to_page[T](rows: Sequence[T], *, limit: int, keyset: Callable[[T], AnyKeyset]) -> Page[T]:
    """Cut `rows` to `limit` items.

    Args:
        rows: At most `limit + 1` rows; the extra one only tells that another page exists.
        limit: Page size.
        keyset: The paging key of a row.
    """
    items = tuple(rows[:limit])
    has_more = len(rows) > limit
    return Page(items=items, next=keyset(items[-1]) if has_more else None)
