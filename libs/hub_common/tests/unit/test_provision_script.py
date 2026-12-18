"""Checks on the provision script that need no Docker."""

import subprocess
from pathlib import Path

SCRIPT = Path(__file__).parents[4] / "deploy" / "compose" / "postgres" / "provision-db.sh"
GIT_TIMEOUT_SECONDS = 10


def test_provision_script_has_unix_line_endings() -> None:
    # Bash inside the container chokes on a CRLF shebang, so catch it before Docker does.
    assert b"\r" not in SCRIPT.read_bytes()


def test_provision_script_is_executable_in_git() -> None:
    # The mode is read from the git index: the file system on Windows mounts has no exec bit.
    mode = subprocess.run(
        ["git", "ls-files", "-s", str(SCRIPT)],
        capture_output=True,
        text=True,
        check=True,
        timeout=GIT_TIMEOUT_SECONDS,
    ).stdout.split()[0]

    assert mode == "100755"
