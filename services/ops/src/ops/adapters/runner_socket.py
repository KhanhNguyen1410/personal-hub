"""`PlaybookRunner` over the Unix socket of `hub-runner` on the host (ADR-022).

One connection, one JSON line each way.
"""

import asyncio
import json
from pathlib import Path
from typing import Final, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ops.application.incidents import RunResult, RunStatus
from ops.domain.playbooks import PlaybookRequest

PROTOCOL_VERSION: Final = 1
MAX_LINE_BYTES: Final = 4096
# Longer than the 180 s `hub-runner` gives itself, shorter than the activity's own timeout.
ANSWER_TIMEOUT_SECONDS: Final = 190


class _Answer(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    version: Literal[1]
    status: Literal["restarted", "refused", "busy", "failed"]
    # A slug: output of a command must never travel this way, it could hold a secret.
    reason: str = Field(pattern=r"^[a-z0-9-]*$", max_length=64)


def _failed(reason: str) -> RunResult:
    return RunResult(status=RunStatus.FAILED, reason=reason)


class RunnerSocket:
    def __init__(self, path: Path, *, timeout: float = ANSWER_TIMEOUT_SECONDS) -> None:
        self._path = path
        self._timeout = timeout
        self._in_use = asyncio.Lock()

    async def run(self, request: PlaybookRequest) -> RunResult:
        # WATCH: host chỉ nhận một kết nối (MaxConnections=1) và cắt ngay kết nối thứ hai, trông
        # giống hệt "mất câu trả lời". Hai worker cùng chết thì yêu cầu sau phải là "bận", để được
        # thử lại, chứ không phải "hỏng".
        if self._in_use.locked():
            return RunResult(status=RunStatus.BUSY, reason="runner-busy")
        async with self._in_use:
            return await self._ask(request)

    async def _ask(self, request: PlaybookRequest) -> RunResult:
        try:
            async with asyncio.timeout(self._timeout):
                reader, writer = await asyncio.open_unix_connection(
                    self._path, limit=MAX_LINE_BYTES
                )
        except OSError:  # no such socket, nobody listens, not allowed; TimeoutError is one too
            return _failed("runner-unavailable")
        try:
            async with asyncio.timeout(self._timeout):
                writer.write(_encode(request))
                await writer.drain()
                line = await reader.readline()
        except OSError:
            return _failed("no-answer")
        except ValueError:  # readline: longer than the limit
            return _failed("bad-answer")
        finally:
            writer.close()
        return _decode(line)


def _encode(request: PlaybookRequest) -> bytes:
    message = {
        "version": PROTOCOL_VERSION,
        "playbook": request.playbook.value,
        "service": request.service.value,
        "approval_id": str(request.approval_id),
    }
    return json.dumps(message).encode() + b"\n"


def _decode(line: bytes) -> RunResult:
    if not line.endswith(b"\n"):  # the connection closed before the end of the line
        return _failed("no-answer")
    try:
        answer = _Answer.model_validate_json(line)
    except ValidationError:
        return _failed("bad-answer")
    return RunResult(status=RunStatus(answer.status), reason=answer.reason)
