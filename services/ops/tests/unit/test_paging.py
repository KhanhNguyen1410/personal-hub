"""The opaque cursor of the incident list."""

import uuid
from datetime import UTC, datetime

import pytest

from ops.adapters.http.paging import decode_cursor, encode_cursor
from ops.application.errors import InvalidCursor
from ops.application.paging import Keyset


def test_a_cursor_comes_back_as_it_went() -> None:
    keyset = Keyset(at=datetime(2026, 12, 30, 7, 0, tzinfo=UTC), id=uuid.uuid4())

    assert decode_cursor(encode_cursor(keyset)) == keyset


@pytest.mark.parametrize("raw", ["", "abc", "!!!", "MjAyNi0xMi0zMHxub3QtYS11dWlk"])
def test_a_cursor_from_elsewhere_is_refused(raw: str) -> None:
    with pytest.raises(InvalidCursor):
        decode_cursor(raw)
