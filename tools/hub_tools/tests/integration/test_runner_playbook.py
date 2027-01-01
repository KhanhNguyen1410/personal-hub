"""The real Ansible of the server (its versions, its Python) plays the real playbook."""

import json
import os
import socket
import subprocess
from pathlib import Path
from typing import Any, Final

import pytest

import hub_runner

pytestmark = pytest.mark.integration

ROOT: Final = Path(__file__).parents[4]
REQUIREMENTS: Final = ROOT / "deploy/ansible/roles/runner/files/requirements.txt"
APPROVAL: Final = "0b9f6c1e-6d6b-4c1e-9d54-3f1f0a7f2c11"
TIMEOUT_SECONDS: Final = 180


def ask(tmp_path: Path, sudo: str) -> dict[str, Any]:
    """Run `hub_runner.py` as its unit does, with a stand-in for `sudo`. Its log is `journal`."""
    programs = tmp_path / "bin"
    programs.mkdir()
    (programs / "sudo").write_text(f"#!/bin/sh\n{sudo}\n", encoding="utf-8")
    (programs / "sudo").chmod(0o755)
    environment = {
        "PATH": f"{programs}:{os.environ['PATH']}",
        # uv needs a home for its cache; Ansible must not write there, which the test checks.
        "HOME": os.environ["HOME"],
        "TMPDIR": str(tmp_path),
        "CALLS": str(tmp_path / "calls"),
    }
    uv = ["uv", "run", "--quiet", "--no-project", "--python", "3.12"]
    command = [*uv, "--with-requirements", str(REQUIREMENTS), "python", hub_runner.__file__]
    ours, theirs = socket.socketpair()
    with ours, theirs:
        ours.settimeout(TIMEOUT_SECONDS)
        with subprocess.Popen(
            command,
            stdin=theirs.fileno(),
            stdout=theirs.fileno(),
            stderr=subprocess.PIPE,
            env=environment,
        ) as runner:
            theirs.close()
            request = {"playbook": "restart_service", "service": "learning-worker"}
            message = {"version": 1, "approval_id": APPROVAL, **request}
            ours.sendall(json.dumps(message).encode() + b"\n")
            line = b"".join(iter(lambda: ours.recv(4096), b""))
            _, errors = runner.communicate(timeout=TIMEOUT_SECONDS)
    assert runner.returncode == 0, errors.decode()
    (tmp_path / "journal").write_bytes(errors)
    answer: dict[str, Any] = json.loads(line)
    return answer


def left_behind(tmp_path: Path) -> set[str]:
    return {path.name for path in tmp_path.iterdir()} - {"bin", "calls", "journal"}


def test_the_real_playbook_passes_the_answer_on(tmp_path: Path) -> None:
    said = '{"status": "restarted", "reason": "", "before": "exited"}'

    answer = ask(tmp_path, f'echo "$*" >> "$CALLS"\necho \'{said}\'')

    assert answer == {"version": 1, "status": "restarted", "reason": ""}
    assert (tmp_path / "calls").read_text(encoding="utf-8") == (
        "-n /usr/bin/python3 /usr/local/lib/hub/hub_restart.py --config /etc/hub/deploy.toml"
        f" --service learning-worker --approval {APPROVAL}\n"
    )
    assert left_behind(tmp_path) == set()


def test_a_refusal_is_passed_on_although_the_task_failed(tmp_path: Path) -> None:
    said = '{"status": "refused", "reason": "not-approved", "before": ""}'

    answer = ask(tmp_path, f"echo '{said}'\nexit 3")

    assert answer == {"version": 1, "status": "refused", "reason": "not-approved"}


def test_ansible_keeps_its_files_out_of_the_home_of_the_user(tmp_path: Path) -> None:
    """`hub-runner` has none, and Ansible takes it from /etc/passwd, whatever HOME says."""
    ask(tmp_path, 'echo "$ANSIBLE_REMOTE_TMP" >> "$CALLS"')

    folder = (tmp_path / "calls").read_text(encoding="utf-8").strip()
    assert folder.startswith(f"{tmp_path}/hub-runner-")


def test_a_sudo_that_refuses_is_no_result(tmp_path: Path) -> None:
    answer = ask(tmp_path, "echo 'sudo: a password is required' >&2\nexit 1")

    assert answer == {"version": 1, "status": "failed", "reason": "no-result"}
    # Without this nobody could tell from the server why a restart did not work.
    assert "a password is required" in (tmp_path / "journal").read_text(encoding="utf-8")
