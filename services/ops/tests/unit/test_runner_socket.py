"""`RunnerSocket` against a real Unix socket server."""

import asyncio
import json
import uuid
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from pathlib import Path

import pytest

from ops.adapters.runner_socket import RunnerSocket
from ops.application.incidents import RunResult, RunStatus
from ops.domain.playbooks import Playbook, PlaybookRequest, RestartableService

APPROVAL = uuid.UUID("8c4f2a5e-9d7b-4c3a-a1e0-f6b2d3c4e5f6")
REQUEST = PlaybookRequest(
    playbook=Playbook.RESTART_SERVICE,
    service=RestartableService.LEARNING_WORKER,
    approval_id=APPROVAL,
)
RESTARTED = b'{"version": 1, "status": "restarted", "reason": ""}\n'


class Server:
    def __init__(self, answer: bytes) -> None:
        self.answer = answer
        self.received: list[bytes] = []
        self.got_request = asyncio.Event()
        self.may_answer = asyncio.Event()
        self.may_answer.set()

    async def handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self.received.append(await reader.readline())
        self.got_request.set()
        await self.may_answer.wait()
        writer.write(self.answer)
        writer.close()


type Listen = Callable[[Server], AbstractAsyncContextManager[Path]]


@pytest.fixture
def listen(tmp_path: Path) -> Listen:
    @asynccontextmanager
    async def start(server: Server) -> AsyncIterator[Path]:
        path = tmp_path / "runner.sock"
        listener = await asyncio.start_unix_server(server.handle, path)
        try:
            yield path
        finally:
            server.may_answer.set()
            listener.close()

    return start


async def ask(listen: Listen, answer: bytes) -> tuple[RunResult, Server]:
    server = Server(answer)
    async with listen(server) as path:
        return await RunnerSocket(path, timeout=5).run(REQUEST), server


async def test_the_request_is_one_line_with_four_keys(listen: Listen) -> None:
    result, server = await ask(listen, RESTARTED)

    assert result == RunResult(status=RunStatus.RESTARTED)
    [line] = server.received
    assert json.loads(line) == {
        "version": 1,
        "playbook": "restart_service",
        "service": "learning-worker",
        "approval_id": str(APPROVAL),
    }


async def test_the_reason_of_a_refusal_is_kept(listen: Listen) -> None:
    answer = b'{"version": 1, "status": "refused", "reason": "not-approved"}\n'

    result, _ = await ask(listen, answer)

    assert result == RunResult(status=RunStatus.REFUSED, reason="not-approved")


async def test_a_missing_socket_is_reported_not_raised(tmp_path: Path) -> None:
    result = await RunnerSocket(tmp_path / "none.sock", timeout=5).run(REQUEST)

    assert result == RunResult(status=RunStatus.FAILED, reason="runner-unavailable")


@pytest.mark.parametrize("answer", [b"", b'{"version": 1, "sta'])
async def test_a_cut_answer_is_a_failure(listen: Listen, answer: bytes) -> None:
    result, _ = await ask(listen, answer)

    assert result == RunResult(status=RunStatus.FAILED, reason="no-answer")


@pytest.mark.parametrize(
    "answer",
    [
        b"not json\n",
        b'{"version": 2, "status": "restarted", "reason": ""}\n',
        b'{"version": 1, "status": "running", "reason": ""}\n',
        b'{"version": 1, "status": "failed", "reason": "Traceback: secret"}\n',
        b'{"version": 1, "status": "failed", "reason": "' + b"x" * 5000 + b'"}\n',
    ],
)
async def test_an_answer_outside_the_protocol_is_a_failure(listen: Listen, answer: bytes) -> None:
    result, _ = await ask(listen, answer)

    assert result == RunResult(status=RunStatus.FAILED, reason="bad-answer")


async def test_a_silent_runner_is_given_up(listen: Listen) -> None:
    server = Server(RESTARTED)
    server.may_answer.clear()
    async with listen(server) as path:
        result = await RunnerSocket(path, timeout=0.05).run(REQUEST)

    assert result == RunResult(status=RunStatus.FAILED, reason="no-answer")


async def test_a_second_request_at_the_same_time_is_busy(
    listen: Listen,
) -> None:
    """The host takes one connection and drops the next, which would look like a lost answer."""
    server = Server(RESTARTED)
    server.may_answer.clear()
    async with listen(server) as path:
        runner = RunnerSocket(path, timeout=5)
        first = asyncio.create_task(runner.run(REQUEST))
        await server.got_request.wait()
        second = await runner.run(REQUEST)
        server.may_answer.set()

        assert second == RunResult(status=RunStatus.BUSY, reason="runner-busy")
        assert (await first).status is RunStatus.RESTARTED
    assert len(server.received) == 1
