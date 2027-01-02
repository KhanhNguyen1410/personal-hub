#!/usr/bin/env python3
"""Play one playbook of a short list for the `ops-worker` container (ADR-022).

systemd starts this for each connection to /run/hub-runner/runner.sock, as the user `hub-runner`,
who has no shell, no Docker and one `sudo` command. One JSON line comes in, one goes out. Nothing in
a request is trusted, and an approval is not checked here: `hub_restart.py` does that, as root.

Runs with the Python 3.12 of /opt/hub-runner/venv, which holds `ansible_runner`; everything else in
this file is the standard library.
"""

import enum
import json
import os
import re
import socket
import sys
import tempfile
import time
import traceback
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

VERSION: Final = 1
PLAYBOOKS: Final = {"restart_service": "restart_service.yaml"}
SERVICES: Final = ("learning-worker", "trading-worker")
APPROVAL_ID: Final = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
KEYS: Final = frozenset({"version", "playbook", "service", "approval_id"})
# `ops` accepts nothing else as a reason: output of a command could hold a secret.
REASON: Final = re.compile(r"[a-z0-9-]{0,64}")
MAX_BYTES: Final = 4096
READ_SECONDS: float = 5
PLAY_SECONDS: Final = 150
PLAYBOOK_FOLDER: Final = Path(__file__).resolve().with_name("playbooks")
RESTART_TASK: Final = "Restart the service"
NO_RESULT: Final = "no-result"
LOG_CHARACTERS: Final = 4000


class Status(enum.StrEnum):
    RESTARTED = "restarted"
    REFUSED = "refused"
    BUSY = "busy"
    FAILED = "failed"


@dataclass(frozen=True, slots=True, kw_only=True)
class Request:
    playbook: str
    service: str
    approval_id: str


@dataclass(frozen=True, slots=True, kw_only=True)
class Answer:
    status: Status
    reason: str


class RequestRefusedError(Exception):
    """The request is not one of the few that are allowed. The message is the reason, a slug."""


type Play = Callable[[str, Mapping[str, str]], Answer]


# --- what is allowed -------------------------------------------------------------------------


def parse(raw: bytes) -> Request:
    """Check one line of the socket.

    Raises:
        RequestRefusedError: it is not exactly a request, or it asks for something not on the lists.
    """
    # WATCH: Ansible coi `{{ ... }}` trong biến là template, và template chạy được lệnh (đã thử với
    # `lookup('pipe', 'id')`). Vì vậy mọi giá trị được so với danh sách hoặc regex TRƯỚC khi nó tới
    # Ansible; không có chuyện "làm sạch" rồi cho qua.
    playbook, service, approval_id = _strings(raw)
    if playbook not in PLAYBOOKS:
        raise RequestRefusedError("playbook-not-allowed")
    if service not in SERVICES:
        raise RequestRefusedError("service-not-allowed")
    if not APPROVAL_ID.fullmatch(approval_id):
        raise RequestRefusedError("bad-approval-id")
    return Request(playbook=playbook, service=service, approval_id=approval_id)


def _strings(raw: bytes) -> tuple[str, str, str]:
    try:
        if len(raw) > MAX_BYTES or not raw.endswith(b"\n"):
            raise RequestRefusedError("bad-request")
        message = json.loads(raw)
    except (ValueError, RecursionError) as err:  # thousands of "[" are too deep for the parser
        raise RequestRefusedError("bad-request") from err
    if not isinstance(message, dict) or message.keys() != KEYS:
        raise RequestRefusedError("bad-request")
    version = message.pop("version")
    # `type`, because True == 1.
    if type(version) is not int or version != VERSION:
        raise RequestRefusedError("bad-request")
    if not all(isinstance(value, str) for value in message.values()):
        raise RequestRefusedError("bad-request")
    return message["playbook"], message["service"], message["approval_id"]


def answer(raw: bytes, play: Play) -> Answer:
    """Play what is asked for, if it is allowed. Never raises: somebody waits for the answer."""
    try:
        request = parse(raw)
        variables = {"service": request.service, "approval_id": request.approval_id}
        return play(PLAYBOOKS[request.playbook], variables)
    except RequestRefusedError as err:
        return Answer(status=Status.REFUSED, reason=str(err))
    except Exception:  # whatever Ansible raises; the details are for the journal only
        traceback.print_exc()
        return Answer(status=Status.FAILED, reason="runner-crashed")


# --- Ansible ---------------------------------------------------------------------------------


def play_with_ansible(playbook: str, variables: Mapping[str, str]) -> Answer:
    # Imported here: the lists above can be tested without Ansible.
    import ansible_runner  # noqa: PLC0415

    # LEARN: ansible-runner để lại mọi thứ (biến, log, kết quả) trong private_data_dir. Thư mục tạm
    # tự xoá, và nằm trong /tmp riêng của unit (PrivateTmp).
    with tempfile.TemporaryDirectory(prefix="hub-runner-") as folder:
        local = {"ansible_connection": "local", "ansible_python_interpreter": sys.executable}
        run = ansible_runner.run(
            private_data_dir=folder,
            project_dir=str(PLAYBOOK_FOLDER),
            playbook=playbook,
            inventory={"all": {"hosts": {"localhost": local}}},
            extravars=dict(variables),
            # WATCH: `hub-runner` không có home. HOME là chưa đủ: connection `local` lấy home từ
            # /etc/passwd để đặt thư mục tạm, nên phải nói thẳng ANSIBLE_REMOTE_TMP.
            envvars={
                "HOME": folder,
                "ANSIBLE_HOME": folder,
                "ANSIBLE_REMOTE_TMP": f"{folder}/remote",
            },
            quiet=True,
            timeout=PLAY_SECONDS,
        )
        result = answer_of(run.events)
        if result.reason == NO_RESULT:  # only the journal gets to see why
            with run.stdout as output:
                _log(f"Ansible ended as {run.status}:\n{output.read()[-LOG_CHARACTERS:]}")
        return result


def answer_of(events: Iterable[Mapping[str, Any]]) -> Answer:
    """What `hub_restart.py` printed. Its exit code is not 0 for a refusal, so the task "failed"."""
    for event in events:
        data = event.get("event_data") or {}
        done = event.get("event") in {"runner_on_ok", "runner_on_failed"}
        if done and data.get("task") == RESTART_TASK:
            return _answer_from((data.get("res") or {}).get("stdout"))
    return _no_result("the play ended before the script was started")


def _answer_from(stdout: object) -> Answer:
    try:
        result = json.loads(str(stdout))
        status, reason = Status(result["status"]), result["reason"]
        if not REASON.fullmatch(reason):
            return _no_result("the reason is not a slug")
    except (ValueError, TypeError, KeyError) as err:
        return _no_result(f"the script gave no answer ({type(err).__name__})")
    return Answer(status=status, reason=reason)


def _no_result(problem: str) -> Answer:
    _log(problem)
    return Answer(status=Status.FAILED, reason=NO_RESULT)


# --- the connection --------------------------------------------------------------------------


def serve(connection: socket.socket, play: Play) -> None:
    """Answer the one request of this connection."""
    result = answer(_read_line(connection), play)
    _log(f"status={result.status} reason={result.reason or '-'}")
    message = {"version": VERSION, "status": result.status.value, "reason": result.reason}
    try:
        connection.settimeout(READ_SECONDS)
        connection.sendall(json.dumps(message).encode() + b"\n")
    except OSError as err:  # what was done is done; `ops` looks for itself when it gets no answer
        _log(f"nobody waited for the answer: {err}")


def _read_line(connection: socket.socket) -> bytes:
    """Everything up to the first line break, or what came before the time or the space ran out."""
    # WATCH: hạn chót tính cho CẢ yêu cầu. settimeout cố định thì mỗi byte nhỏ giọt lại được thêm 5
    # giây, và chỗ duy nhất của socket bị giữ mãi.
    deadline = time.monotonic() + READ_SECONDS
    received = b""
    try:
        while b"\n" not in received and len(received) <= MAX_BYTES:
            left = deadline - time.monotonic()
            if left <= 0:
                break
            connection.settimeout(left)
            if not (part := connection.recv(MAX_BYTES)):
                break
            received += part
    except OSError as err:  # TimeoutError is one too
        _log(f"the request did not arrive: {err}")
    return received


def _log(text: str) -> None:
    sys.stderr.write(f"hub-runner: {text}\n")
    sys.stderr.flush()


def main() -> int:
    # WATCH: systemd nối socket vào cả stdin lẫn stdout. Thư viện nào lỡ in một dòng là câu trả lời
    # hỏng, nên cất socket sang fd khác (tiến trình con không thừa kế) rồi trỏ stdout về journal.
    connection = socket.socket(fileno=os.dup(0))
    nothing = os.open(os.devnull, os.O_RDONLY)
    os.dup2(nothing, 0)
    os.close(nothing)
    os.dup2(2, 1)
    with connection:
        serve(connection, play_with_ansible)
    return 0


if __name__ == "__main__":
    sys.exit(main())
