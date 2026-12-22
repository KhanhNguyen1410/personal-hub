"""Loader of the OKX JSON fixtures (recorded from the exchange, or hand-made from the docs)."""

import json
from pathlib import Path
from typing import Any, Final

FIXTURE_DIR: Final = Path(__file__).parent.parent / "fixtures" / "okx"
SOURCE_KEY: Final = "_source"
SOURCES: Final = frozenset({"recorded", "docs"})


def fixture_names() -> list[str]:
    return sorted(p.stem for p in FIXTURE_DIR.glob("*.json"))


def fixture_source(name: str) -> str:
    return str(json.loads((FIXTURE_DIR / f"{name}.json").read_text(encoding="utf-8"))[SOURCE_KEY])


def load_fixture(name: str) -> dict[str, Any]:
    """The response body of fixture `name`, without the bookkeeping `_source` key."""
    body: dict[str, Any] = json.loads((FIXTURE_DIR / f"{name}.json").read_text(encoding="utf-8"))
    body.pop(SOURCE_KEY)
    return body
