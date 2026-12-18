"""PreToolUse hook of the `verifier` agent: only allow plain `make` check targets.

Why a hook: `permissionMode: dontAsk` is ignored when the main session runs in auto mode,
so the agent's own prompt is the only other barrier. A hook always runs.
"""

import json
import re
import sys

# JAVA≈: giống whitelist trong một Spring Security filter: fullmatch, không phải "chứa".
ALLOWED = re.compile(r"make (lint|types|imports|test|test-unit|check|smoke|web-check)( s=[a-z_]+)?")
BLOCKED_EXIT_CODE = 2
MESSAGE = (
    "verifier may only run: make lint|types|imports|test|test-unit|check|smoke|web-check [s=<pkg>]"
)


def is_allowed(command: str) -> bool:
    # WATCH: `$` khớp trước một "\n" cuối chuỗi; fullmatch thì không, và lệnh có xuống dòng bị chặn.
    return ALLOWED.fullmatch(command) is not None


def main() -> int:
    try:
        command = json.load(sys.stdin)["tool_input"]["command"]
    except ValueError, KeyError, TypeError:
        sys.stderr.write(MESSAGE + "\n")
        return BLOCKED_EXIT_CODE
    if isinstance(command, str) and is_allowed(command):
        return 0
    sys.stderr.write(MESSAGE + "\n")
    return BLOCKED_EXIT_CODE


if __name__ == "__main__":
    sys.exit(main())
