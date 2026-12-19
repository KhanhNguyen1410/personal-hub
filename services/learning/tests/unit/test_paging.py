"""Keyset paging: the page builder and the opaque cursor."""

import base64
import uuid
from datetime import UTC, datetime

import pytest

from learning.adapters.http.paging import (
    decode_cursor,
    encode_cursor,
    parse_position,
    parse_timestamp,
)
from learning.application.paging import Keyset, to_page
from learning.domain.errors import InvalidCursor

ID = uuid.UUID(int=7)


def raw(text: str) -> str:
    return base64.urlsafe_b64encode(text.encode()).decode().rstrip("=")


def test_position_cursor_round_trips() -> None:
    keyset = Keyset(key=-65_536, id=ID)

    assert decode_cursor(encode_cursor(keyset), parse_position) == keyset


def test_timestamp_cursor_round_trips_with_microseconds() -> None:
    keyset = Keyset(key=datetime(2026, 12, 19, 9, 30, 1, 123456, tzinfo=UTC), id=ID)

    assert decode_cursor(encode_cursor(keyset), parse_timestamp) == keyset


@pytest.mark.parametrize(
    ("text", "parse"),
    [
        ("", parse_position),
        ("!!!", parse_position),
        ("YWJj", parse_position),  # "abc": no separator
        (raw("1|not-a-uuid"), parse_position),
        (raw("x|" + str(ID)), parse_position),
        (raw("99999999999999999999|" + str(ID)), parse_position),  # does not fit a bigint
        (raw("2026-12-19T09:00:00|" + str(ID)), parse_timestamp),  # no timezone
        (raw("yesterday|" + str(ID)), parse_timestamp),
    ],
)
def test_bad_cursor_is_rejected(text: str, parse: object) -> None:
    with pytest.raises(InvalidCursor):
        decode_cursor(text, parse)  # type: ignore[arg-type]


def test_page_reports_the_next_keyset_only_when_there_are_more_rows() -> None:
    rows = [1, 2, 3]

    page = to_page(rows, limit=2, keyset=lambda n: Keyset(key=n, id=ID))

    assert page.items == (1, 2)
    assert page.next == Keyset(key=2, id=ID)


def test_last_page_has_no_next_keyset() -> None:
    page = to_page([1, 2], limit=2, keyset=lambda n: Keyset(key=n, id=ID))

    assert page.items == (1, 2)
    assert page.next is None
