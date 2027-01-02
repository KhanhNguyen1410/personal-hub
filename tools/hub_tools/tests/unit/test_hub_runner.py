"""What `hub_runner` lets through to Ansible, and what it answers."""

import json
import os
import socket
import sys
import threading
import time
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any, Final

import pytest

import hub_runner
from hub_runner import MAX_BYTES, Answer, Status, answer, answer_of, serve

APPROVAL: Final = "0b9f6c1e-6d6b-4c1e-9d54-3f1f0a7f2c11"
TEMPLATE: Final = "{{ lookup('pipe','id') }}"
RESTARTED: Final = Answer(status=Status.RESTARTED, reason="")


class Ansible:
    """Remembers what would have been played."""

    def __init__(self) -> None:
        self.played: list[tuple[str, dict[str, str]]] = []

    def __call__(self, playbook: str, variables: Mapping[str, str]) -> Answer:
        self.played.append((playbook, dict(variables)))
        return RESTARTED


@pytest.fixture
def ansible() -> Ansible:
    return Ansible()


def request(**changes: Any) -> bytes:
    message = {
        "version": 1,
        "playbook": "restart_service",
        "service": "learning-worker",
        "approval_id": APPROVAL,
    }
    return json.dumps(message | changes).encode() + b"\n"


def refused(reason: str) -> Answer:
    return Answer(status=Status.REFUSED, reason=reason)


# --- the whitelist ---------------------------------------------------------------------------


@pytest.mark.parametrize("service", ["learning-worker", "trading-worker"])
def test_an_allowed_request_plays_its_playbook(ansible: Ansible, service: str) -> None:
    assert answer(request(service=service), ansible) == RESTARTED

    variables = {"service": service, "approval_id": APPROVAL}
    assert ansible.played == [("restart_service.yaml", variables)]


@pytest.mark.parametrize(
    "playbook", ["site", "../site", "restart_service.yaml", "", "RESTART_SERVICE", TEMPLATE]
)
def test_playbook_outside_the_whitelist_never_reaches_ansible(
    ansible: Ansible, playbook: str
) -> None:
    assert answer(request(playbook=playbook), ansible) == refused("playbook-not-allowed")
    assert ansible.played == []


@pytest.mark.parametrize("service", ["core", "ops-worker", "", "learning-worker\n", TEMPLATE])
def test_service_outside_the_whitelist_never_reaches_ansible(
    ansible: Ansible, service: str
) -> None:
    assert answer(request(service=service), ansible) == refused("service-not-allowed")
    assert ansible.played == []


@pytest.mark.parametrize(
    "approval_id", ["", TEMPLATE, APPROVAL.upper(), f"{APPROVAL}\n", f"{APPROVAL}{TEMPLATE}"]
)
def test_a_template_in_a_value_never_reaches_ansible(ansible: Ansible, approval_id: str) -> None:
    assert answer(request(approval_id=approval_id), ansible) == refused("bad-approval-id")
    assert ansible.played == []


# --- the shape of a request ------------------------------------------------------------------


def test_an_extra_key_is_refused(ansible: Ansible) -> None:
    assert answer(request(extravars={"x": 1}), ansible) == refused("bad-request")
    assert ansible.played == []


@pytest.mark.parametrize(
    "raw",
    [
        *(b"", b"\n", b"[]\n", b"{}\n", b"null\n", b"\xff\xfe\n", b"not json\n"),
        b"[" * 4000 + b"\n",
        *(request(version=2), request(version=True), request(version="1")),
        *(request(service=["learning-worker"]), request(playbook=None), request(approval_id=1)),
        request().removesuffix(b"\n"),  # cut off: maybe not all of it arrived
        request() + request(),
        request(service="x" * MAX_BYTES),
    ],
)
def test_an_oversized_or_broken_request_is_refused(ansible: Ansible, raw: bytes) -> None:
    assert answer(raw, ansible) == refused("bad-request")
    assert ansible.played == []


def test_a_crash_answers_failed_without_details() -> None:
    def crash(_playbook: str, _variables: Mapping[str, str]) -> Answer:
        message = "a secret detail"
        raise RuntimeError(message)

    assert answer(request(), crash) == Answer(status=Status.FAILED, reason="runner-crashed")


# --- the answer of hub_restart ---------------------------------------------------------------


def event(stdout: object, *, task: str = "Restart the service", kind: str = "ok") -> dict[str, Any]:
    return {"event": f"runner_on_{kind}", "event_data": {"task": task, "res": {"stdout": stdout}}}


def test_the_answer_of_the_script_is_passed_on() -> None:
    busy = json.dumps({"status": "busy", "reason": "deploy-running", "before": ""})
    events = [{"event": "playbook_on_start", "event_data": {}}, event(busy, kind="failed")]

    assert answer_of(events) == Answer(status=Status.BUSY, reason="deploy-running")


@pytest.mark.parametrize(
    "stdout",
    [
        *("", "sudo: a password is required", "[]", "{}", None, 3),
        json.dumps({"status": "done", "reason": ""}),
        json.dumps({"status": ["busy"], "reason": ""}),
        json.dumps({"status": "failed", "reason": "Output of a command!"}),
        json.dumps({"status": "failed", "reason": "x" * 65}),
        json.dumps({"status": "failed", "reason": None}),
    ],
)
def test_anything_else_is_no_result(stdout: object) -> None:
    assert answer_of([event(stdout)]) == Answer(status=Status.FAILED, reason="no-result")


def test_a_play_that_never_got_to_the_script_is_no_result() -> None:
    good = json.dumps({"status": "restarted", "reason": "", "before": ""})

    assert answer_of([]).reason == "no-result"
    assert answer_of([event(good, task="Another task")]).reason == "no-result"


# --- the connection --------------------------------------------------------------------------


@pytest.fixture
def pair() -> Iterator[tuple[socket.socket, socket.socket]]:
    ours, theirs = socket.socketpair()
    with ours, theirs:
        ours.settimeout(5)
        yield ours, theirs


def test_one_line_in_and_one_line_out(
    pair: tuple[socket.socket, socket.socket], ansible: Ansible
) -> None:
    ours, theirs = pair
    ours.sendall(request())

    serve(theirs, ansible)

    line = ours.recv(MAX_BYTES)
    assert line.endswith(b"\n")
    assert json.loads(line) == {"version": 1, "status": "restarted", "reason": ""}


def test_a_request_may_arrive_in_pieces(
    pair: tuple[socket.socket, socket.socket], ansible: Ansible
) -> None:
    ours, theirs = pair
    served = threading.Thread(target=serve, args=(theirs, ansible))
    served.start()
    for piece in (request()[:20], request()[20:]):
        ours.sendall(piece)
        time.sleep(0.05)
    served.join(timeout=5)

    assert json.loads(ours.recv(MAX_BYTES))["status"] == "restarted"


def test_a_client_that_only_drips_is_cut_off(
    pair: tuple[socket.socket, socket.socket],
    ansible: Ansible,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The limit is for the whole request: a byte now and then must not hold the only place."""
    monkeypatch.setattr(hub_runner, "READ_SECONDS", 0.3)
    ours, theirs = pair
    served = threading.Thread(target=serve, args=(theirs, ansible))
    started = time.monotonic()
    served.start()
    while served.is_alive() and time.monotonic() - started < 5:
        ours.send(b" ")
        time.sleep(0.05)

    assert time.monotonic() - started < 2
    assert json.loads(ours.recv(MAX_BYTES))["reason"] == "bad-request"


def test_a_client_that_left_is_not_an_error(
    pair: tuple[socket.socket, socket.socket], ansible: Ansible
) -> None:
    ours, theirs = pair
    ours.sendall(request())
    ours.close()

    serve(theirs, ansible)

    assert len(ansible.played) == 1


def test_nothing_but_the_answer_gets_onto_the_socket(tmp_path: Path) -> None:
    """systemd makes the socket the stdout as well; a library that prints would ruin the answer."""
    program = (
        "import os, hub_runner\n"
        "def noisy(*_):\n"
        "    print('noise', flush=True); os.system('echo more noise')\n"
        "    return hub_runner.Answer(status=hub_runner.Status.BUSY, reason='x')\n"
        "hub_runner.play_with_ansible = noisy\n"
        "raise SystemExit(hub_runner.main())\n"
    )
    ours, theirs = socket.socketpair()
    with ours, theirs, (tmp_path / "journal").open("wb") as journal:
        ours.settimeout(20)
        child = os.posix_spawn(
            sys.executable,
            [sys.executable, "-c", program],
            os.environ | {"PYTHONPATH": str(Path(hub_runner.__file__).parent)},
            file_actions=[
                (os.POSIX_SPAWN_DUP2, theirs.fileno(), 0),
                (os.POSIX_SPAWN_DUP2, theirs.fileno(), 1),
                (os.POSIX_SPAWN_DUP2, journal.fileno(), 2),
            ],
        )
        theirs.close()
        ours.sendall(request())
        shown = b"".join(iter(lambda: ours.recv(MAX_BYTES), b""))
        _, code = os.waitpid(child, 0)

    assert code == 0
    assert json.loads(shown) == {"version": 1, "status": "busy", "reason": "x"}
    assert b"more noise" in (tmp_path / "journal").read_bytes()
