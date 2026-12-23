"""Find activity calls in workflow code that leave the retry policy to the SDK default.

The SDK default retries forever (spec §5.1 forbids relying on it), so every
`workflow.execute_activity*` / `start_activity*` / `*_local_activity*` call must pass
`retry_policy=`. Production sources under `services/*/src` and `libs/*/src` are scanned, not
only `adapters/temporal/workflows.py`: shared helpers such as `hub_common.temporal.approval`
call activities too.
"""

import ast
from pathlib import Path
from typing import Final

SOURCE_GLOBS: Final = ("services/*/src/**/*.py", "libs/*/src/**/*.py")
ACTIVITY_CALL_PREFIXES: Final = (
    "execute_activity",
    "start_activity",
    "execute_local_activity",
    "start_local_activity",
)


def _is_super(node: ast.expr) -> bool:
    """`super().execute_activity(input)`: a worker interceptor handing the call on."""
    return (
        isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "super"
    )


def _unprotected_call_name(node: ast.AST) -> str | None:
    """The method name of an activity call without `retry_policy=`, else None."""
    if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
        return None
    name = node.func.attr
    if not name.startswith(ACTIVITY_CALL_PREFIXES) or _is_super(node.func.value):
        return None
    if any(keyword.arg == "retry_policy" for keyword in node.keywords):
        return None
    return name


def _missing_retry_policy(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    return [
        f"{path}:{node.lineno}: workflow.{name} without retry_policy="
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and (name := _unprotected_call_name(node))
    ]


def find_calls_without_retry_policy(root: Path) -> list[str]:
    """One `path:line: ...` entry per offending call, in file and line order."""
    files = sorted({file for pattern in SOURCE_GLOBS for file in root.glob(pattern)})
    return [finding for file in files for finding in _missing_retry_policy(file)]
