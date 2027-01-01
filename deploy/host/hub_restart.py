#!/usr/bin/env python3
"""Restart one worker of the Hub, if a person approved exactly that (ADR-022).

Runs as root on the server with its own Python (3.12 or later) and nothing but the standard library.
`hub-runner` may start it through `sudo`, and nobody has to trust `hub-runner`: this script reads
the decision in `core.approvals` itself, and each decision works once.

It answers with one JSON line. The first half of this file decides and never touches the server
itself; `HubHost` in the second half does the work.
"""

import argparse
import contextlib
import enum
import json
import os
import re
import signal
import sys
import syslog
import time
from collections.abc import Iterator, Mapping, Sequence
from contextlib import AbstractContextManager
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Final, Protocol

import hub_deploy
from hub_deploy import DeployError, DockerHost, LockedError, State, StateStore

SERVICES: Final = ("learning-worker", "trading-worker")
APPROVALS_TABLE: Final = "core.approvals"
APPROVAL_KIND: Final = "ops.restart-service"
APPROVAL_MAX_AGE_SECONDS: Final = 900
APPROVAL_ID: Final = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
LOCK_WAIT_SECONDS: Final = 10
STOP_SECONDS: Final = 10
STEADY_SECONDS: Final = 5


class Status(enum.StrEnum):
    RESTARTED = "restarted"
    REFUSED = "refused"  # nothing was done, and asking again does not help
    BUSY = "busy"  # nothing was done, the same approval may be used in a minute
    FAILED = "failed"


@dataclass(frozen=True, slots=True, kw_only=True)
class Result:
    status: Status
    reason: str  # a slug, empty when it was restarted; never the output of a command
    before: str = ""  # status of the container before the restart, like "exited"


class _StoppedError(Exception):
    """The answer is known before the end."""

    def __init__(self, status: Status, reason: str) -> None:
        super().__init__(reason)
        self.result = Result(status=status, reason=reason)


class RestartHost(Protocol):
    """The server. A step that does not work, or cannot tell, raises `DeployError`."""

    def exclusive(self) -> AbstractContextManager[None]:
        """The lock of a deploy. Raises `LockedError` when one is running."""

    def in_maintenance(self) -> bool: ...

    def state(self) -> State:
        """What is installed here."""

    def approved(self, service: str, approval_id: str) -> bool:
        """Whether a person approved a restart of this very service a short time ago."""

    def containers(self, service: str) -> list[str]:
        """Every container of the service, also when it does not run."""

    def status(self, container: str) -> str:
        """`<status> <restarts by Docker itself>`, like "running 0"."""

    def claim(self, service: str, approval_id: str) -> bool:
        """Mark an approval as used, for good. False when it was used before."""

    def restart(self, container: str) -> None:
        """The same container again: same image, same settings."""

    def wait(self, seconds: float) -> None: ...

    def record(self, service: str, approval_id: str, result: Result) -> None:
        """Keep the result next to the mark of `claim`."""

    def log(self, text: str) -> None:
        """One line in the journal. Never raises."""


# --- decisions -------------------------------------------------------------------------------


def restart(host: RestartHost, *, service: str, approval_id: str) -> Result:
    """Restart `service` if `approval_id` allows it. Never raises `DeployError`."""
    try:
        _check_request(service, approval_id)
        result = _restart_alone(host, service, approval_id)
    except _StoppedError as err:
        result = err.result
        if isinstance(err.__cause__, DeployError):
            host.log(f"{result.reason}: {err.__cause__}")
    # !r: a refused value may hold a line break, and must not write a second line into the journal.
    host.log(
        f"service={service!r} approval={approval_id!r} status={result.status}"
        f" reason={result.reason or '-'} before={result.before or '-'}"
    )
    return result


def _check_request(service: str, approval_id: str) -> None:
    if service not in SERVICES:
        raise _StoppedError(Status.REFUSED, "service-not-allowed")
    # WATCH: fullmatch, không phải match với `$`: `$` cho lọt một dấu xuống dòng ở cuối. Hai giá trị
    # này đi vào câu SQL và tên file, nên phải kiểm ở đây dù sudoers đã kiểm.
    if not APPROVAL_ID.fullmatch(approval_id):
        raise _StoppedError(Status.REFUSED, "bad-approval-id")


def _restart_alone(host: RestartHost, service: str, approval_id: str) -> Result:
    try:
        with host.exclusive():
            _check_server(host)
            return _use_approval(host, service, approval_id)
    except LockedError:
        raise _StoppedError(Status.BUSY, "deploy-running") from None
    except DeployError as err:  # of the lock: every other step has its own reason
        raise _StoppedError(Status.FAILED, "lock-unavailable") from err


def _check_server(host: RestartHost) -> None:
    with _failing("maintenance-unknown"):
        if host.in_maintenance():
            raise _StoppedError(Status.REFUSED, "maintenance")
    with _failing("state-unreadable"):
        state = host.state()
    if state.attempt is not None:
        raise _StoppedError(Status.BUSY, "deploy-unfinished")
    if state.current is None:
        raise _StoppedError(Status.REFUSED, "nothing-installed")


def _use_approval(host: RestartHost, service: str, approval_id: str) -> Result:
    with _failing("approval-unknown"):
        if not host.approved(service, approval_id):
            raise _StoppedError(Status.REFUSED, "not-approved")
    with _failing("docker-unavailable"):
        found = host.containers(service)
        if len(found) != 1:
            raise _StoppedError(Status.REFUSED, "no-container")
        before = host.status(found[0]).partition(" ")[0]
    # WATCH: đánh dấu "đã dùng" SAU mọi lý do phải thử lại (busy), và TRƯỚC khi restart. Mất điện ở
    # giữa thì mất một lần duyệt, chứ không bao giờ restart hai lần.
    with _failing("approval-not-marked"):
        if not host.claim(service, approval_id):
            raise _StoppedError(Status.REFUSED, "approval-used")
    result = replace(_restart_container(host, found[0]), before=before)
    try:
        host.record(service, approval_id, result)
    except DeployError as err:  # the restart is a fact, whether or not it could be written down
        host.log(f"the result was not kept: {err}")
    return result


def _restart_container(host: RestartHost, container: str) -> Result:
    try:
        host.restart(container)
        first = host.status(container)
        host.wait(STEADY_SECONDS)
        second = host.status(container)
    except DeployError as err:
        host.log(f"restart-failed: {err}")
        return Result(status=Status.FAILED, reason="restart-failed")
    # The number as well: a container that dies at once may be running at both looks.
    if first != second or not first.startswith("running "):
        return Result(status=Status.FAILED, reason="not-running")
    return Result(status=Status.RESTARTED, reason="")


@contextlib.contextmanager
def _failing(reason: str) -> Iterator[None]:
    try:
        yield
    except DeployError as err:
        raise _StoppedError(Status.FAILED, reason) from err


# --- the server ------------------------------------------------------------------------------

# WATCH: cộng hết lại phải ngắn hơn thời gian Ansible chờ (`hub_runner.PLAY_SECONDS`). Bị cắt giữa
# chừng thì mất lần duyệt và nhả khoá sớm, đúng lúc Docker đang chậm. Có test cộng các số này.
DOCKER_SECONDS: Final = 10
APPROVAL_SECONDS: Final = 15
RESTART_SECONDS: Final = 45
RESTARTS: Final = "restarts"


@dataclass(frozen=True, slots=True, kw_only=True)
class HubHost:
    server: DockerHost

    @classmethod
    def from_config(cls, path: Path) -> "HubHost":
        return cls(server=DockerHost.from_config(hub_deploy.load_config(path)))

    @property
    def _state_dir(self) -> Path:
        return Path(self.server.config.state_dir)

    def exclusive(self) -> AbstractContextManager[None]:
        return hub_deploy.exclusive(self._state_dir, wait=LOCK_WAIT_SECONDS)

    def in_maintenance(self) -> bool:
        return self.server.in_maintenance()

    def state(self) -> State:
        return StateStore(self._state_dir / hub_deploy.STATE).load()

    def approved(self, service: str, approval_id: str) -> bool:
        # The clock of Postgres, for a decision that is stored in Postgres. A decision "from the
        # future" is refused too, it would stay valid for longer than it may.
        return self.server.confirms(
            f"SELECT EXISTS (SELECT FROM {APPROVALS_TABLE}"
            f" WHERE id = '{approval_id}' AND kind = '{APPROVAL_KIND}'"
            f" AND details->>'service' = '{service}'"
            " AND status = 'approved' AND decided_via IS NOT NULL AND decided_at"
            f" BETWEEN now() - interval '{APPROVAL_MAX_AGE_SECONDS} seconds' AND now())",
            role=hub_deploy.owner_of(APPROVALS_TABLE),
            timeout=APPROVAL_SECONDS,
        )

    def containers(self, service: str) -> list[str]:
        labels = (f"project={self.server.project}", f"service={service}", "oneoff=False")
        filters = [
            part for label in labels for part in ("--filter", f"label=com.docker.compose.{label}")
        ]
        listed = self.server.docker("ps", "--all", "--quiet", *filters, timeout=DOCKER_SECONDS)
        return listed.split()

    def status(self, container: str) -> str:
        line = "{{.State.Status}} {{.RestartCount}}"
        shown = self.server.docker("inspect", "--format", line, container, timeout=DOCKER_SECONDS)
        return shown.strip()

    def _mark(self, approval_id: str) -> Path:
        return self._state_dir / RESTARTS / f"{approval_id}.json"

    def claim(self, service: str, approval_id: str) -> bool:
        mark = self._mark(approval_id)
        try:
            mark.parent.mkdir(mode=0o700, exist_ok=True)
            # LEARN: O_EXCL: kernel bảo đảm chỉ một tiến trình tạo được file. Hỏi "file có chưa?"
            # rồi mới tạo thì hai tiến trình có thể cùng thấy "chưa". JAVA≈: Files.createFile.
            descriptor = os.open(mark, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with open(descriptor, "w", encoding="utf-8") as out:
                json.dump(_entry(service, {"status": "started"}), out)
                out.flush()
                os.fsync(out.fileno())
            hub_deploy.sync_directory(mark.parent)
            hub_deploy.sync_directory(self._state_dir)
        except FileExistsError as err:
            if mark.parent.is_dir():
                return False
            message = f"{mark.parent} is not a folder"
            raise DeployError(message) from err
        except OSError as err:
            message = f"cannot write {mark}: {err.strerror}"
            raise DeployError(message) from err
        return True

    def restart(self, container: str) -> None:
        # -t: the long name of this option is not the same in every Docker release.
        stop = ("-t", str(STOP_SECONDS))
        self.server.docker("restart", *stop, container, timeout=RESTART_SECONDS)

    def wait(self, seconds: float) -> None:
        time.sleep(seconds)

    def record(self, service: str, approval_id: str, result: Result) -> None:
        hub_deploy.save_json(self._mark(approval_id), _entry(service, asdict(result)))

    def log(self, text: str) -> None:
        _log(text)


def _entry(service: str, facts: Mapping[str, str]) -> dict[str, str]:
    at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    return {"service": service, "at": at, **facts}


def _log(text: str) -> None:
    # WATCH: không dùng stderr như `hub_deploy`: ở đây Ansible đọc stderr, nó không vào journal mà
    # còn đi ngược về phía người gọi. syslog thì journald nhận thẳng.
    syslog.openlog("hub-restart", syslog.LOG_PID)
    syslog.syslog(syslog.LOG_NOTICE, text)


# --- command line ----------------------------------------------------------------------------

EXIT_CODES: Final = {Status.RESTARTED: 0, Status.FAILED: 1, Status.REFUSED: 3, Status.BUSY: 4}


def _parse(argv: Sequence[str]) -> argparse.Namespace:
    summary = (__doc__ or "").split("\n", maxsplit=1)[0]
    parser = argparse.ArgumentParser(prog="hub-restart", description=summary, allow_abbrev=False)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--service", required=True)
    parser.add_argument("--approval", required=True, help="id of the approval, a UUID")
    return parser.parse_args(argv)


def main(argv: Sequence[str]) -> int:
    """Print the result as one JSON line. Exit 2 is a wrong command line, the rest `EXIT_CODES`."""
    options = _parse(argv)
    os.umask(0o077)

    def stop(*_: object) -> None:
        """When the runner is stopped the lock is given back, and a mark that was made stays."""
        _log(f"stopped before the end: service={options.service!r} approval={options.approval!r}")
        sys.exit(hub_deploy.TERMINATED)

    signal.signal(signal.SIGTERM, stop)
    try:
        host = HubHost.from_config(options.config)
    except DeployError as err:
        _log(f"bad-config: {err}")
        result = Result(status=Status.FAILED, reason="bad-config")
    else:
        result = restart(host, service=options.service, approval_id=options.approval)
    sys.stdout.write(json.dumps(asdict(result)) + "\n")
    return EXIT_CODES[result.status]


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
