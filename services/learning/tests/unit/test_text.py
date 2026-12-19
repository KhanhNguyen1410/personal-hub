"""The one place where text rules live."""

import pytest

from learning.domain.errors import InvalidText
from learning.domain.text import TITLE_MAX, clean_line, clean_markdown


@pytest.mark.parametrize("raw", ["", "   ", "a\x00b", "a\nb", "a\tb", "\ud800", "x" * 201])
def test_bad_titles_are_rejected(raw: str) -> None:
    with pytest.raises(InvalidText):
        clean_line(raw, field="title", max_length=TITLE_MAX)


def test_title_is_trimmed_and_normalised() -> None:
    # "o" + combining dot below is two code points; NFC folds them into the single "ọ".
    assert clean_line("  Ho\u0323c ", field="title", max_length=TITLE_MAX) == "H\u1ecdc"


def test_title_of_exactly_the_maximum_length_is_accepted() -> None:
    assert clean_line("x" * TITLE_MAX, field="title", max_length=TITLE_MAX) == "x" * TITLE_MAX


def test_error_names_the_field_and_limit_but_not_the_content() -> None:
    with pytest.raises(InvalidText) as error:
        clean_line("secret\x00", field="title", max_length=TITLE_MAX)

    assert "title" in str(error.value)
    assert "secret" not in str(error.value)


def test_markdown_keeps_newlines_and_drops_carriage_returns() -> None:
    assert clean_markdown("a\r\nb\rc\n", field="body", max_length=100) == "a\nb\nc\n"


def test_markdown_may_be_empty() -> None:
    assert clean_markdown("", field="body", max_length=100) == ""


@pytest.mark.parametrize("raw", ["a\x00b", "\ud800", "x" * 101])
def test_bad_markdown_is_rejected(raw: str) -> None:
    with pytest.raises(InvalidText):
        clean_markdown(raw, field="body", max_length=100)
