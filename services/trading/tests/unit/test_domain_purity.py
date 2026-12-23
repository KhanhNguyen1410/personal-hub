"""Money is Decimal everywhere in the domain; a float would silently round it."""

import ast
from pathlib import Path

import trading.domain

DOMAIN_DIR = Path(trading.domain.__file__).parent


def test_domain_has_no_float() -> None:
    offences: list[str] = []
    for path in sorted(DOMAIN_DIR.glob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            is_call = (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "float"
            )
            is_literal = isinstance(node, ast.Constant) and isinstance(node.value, float)
            if is_call or is_literal:
                offences.append(f"{path.name}:{node.lineno}")  # type: ignore[attr-defined]

    assert offences == []
