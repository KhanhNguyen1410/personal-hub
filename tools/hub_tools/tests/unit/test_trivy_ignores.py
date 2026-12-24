"""A vulnerability may be ignored only with a reason, and only for a while."""

from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
import yaml

IGNORES = Path(__file__).parents[4] / ".trivyignore.yaml"
TODAY = date(2026, 12, 24)
GOOD = {"id": "CVE-2026-1", "statement": "not reachable: ...", "expired_at": date(2027, 1, 24)}


def problems(entry: dict[str, Any], today: date) -> list[str]:
    found = []
    if not str(entry.get("statement") or "").strip():
        found.append("no reason")
    expiry = entry.get("expired_at")
    if not isinstance(expiry, date) or expiry <= today:
        found.append("no future expiry")
    return found


def test_every_exception_has_a_reason_and_a_future_expiry() -> None:
    document = yaml.safe_load(IGNORES.read_text(encoding="utf-8"))
    today = datetime.now(UTC).date()

    # Any other section (secrets, licenses...) would be a way around this check.
    assert set(document) == {"vulnerabilities"}
    assert {
        entry["id"]: found
        for entry in document["vulnerabilities"]
        if (found := problems(entry, today))
    } == {}


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        ({}, []),
        ({"statement": " "}, ["no reason"]),
        ({"expired_at": None}, ["no future expiry"]),
        ({"expired_at": TODAY - timedelta(days=1)}, ["no future expiry"]),
    ],
)
def test_the_check_notices_a_bad_exception(change: dict[str, Any], expected: list[str]) -> None:
    assert problems(GOOD | change, TODAY) == expected
