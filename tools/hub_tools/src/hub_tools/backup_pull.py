"""`make backup-pull`: copy the backups of the server to this machine (spec §12.2).

Losing the server must not lose the backups. The copies stay encrypted.
"""

import argparse
import re
import sys
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Final, Protocol

from hub_backup import NAME, expired, staleness, taken_at, verify
from hub_tools.environment import RestoreError, run_step
from hub_tools.restore_drill import BACKUPS

REMOTE_DIRECTORY: Final = "/var/lib/hub/backups"
# WATCH: tên máy bắt đầu bằng "-" sẽ được ssh hiểu là tuỳ chọn (ProxyCommand chạy lệnh tuỳ ý).
HOST: Final = re.compile(r"[A-Za-z0-9][\w.@-]*")
DIRECTORY: Final = re.compile(r"/[\w./-]*")
SSH_OPTIONS: Final = ("-o", "BatchMode=yes", "-o", "ConnectTimeout=15")
CLOCK_TOLERANCE: Final = timedelta(minutes=10)
MAX_DELETED: Final = 3


class PullError(Exception):
    """A backup could not be copied, or its copy is damaged."""


class BackupServer(Protocol):
    def list(self) -> Sequence[str]: ...

    def fetch(self, name: str, destination: Path) -> None: ...


@dataclass(frozen=True, slots=True, kw_only=True)
class SshServer:
    host: str
    directory: str

    def list(self) -> Sequence[str]:
        return run_step(["ssh", *SSH_OPTIONS, self.host, "ls", "-1", self.directory]).splitlines()

    def fetch(self, name: str, destination: Path) -> None:
        source = f"{self.host}:{self.directory}/{name}"
        run_step(["scp", "-q", *SSH_OPTIONS, source, str(destination)])


def pull(server: BackupServer, directory: Path, *, now: datetime) -> str | None:
    """Fetch what is missing, check it, delete what is too old. Returns a warning or nothing."""
    # WATCH: tên file là do VPS đặt. VPS bị chiếm có thể bịa 14 bản "mới nhất" để máy này tự
    # xoá hết bản tốt, và checksum không lộ ra điều đó. Vì vậy: bỏ tên ở tương lai, mỗi lần chỉ
    # xoá vài bản.
    listed = server.list()
    remote = _believable(listed, now=now)
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    local = _believable((path.name for path in directory.iterdir()), now=now)
    too_old = expired(remote | local)
    for name in sorted(remote - local - set(too_old)):
        part = directory / f".{name}.part"
        try:
            server.fetch(name, part)
            report = verify(part)
            if not report.ok:
                message = f"{name}: {'; '.join(report.problems)}"
                raise PullError(message)
            part.replace(directory / name)
        finally:
            part.unlink(missing_ok=True)
    # The names of one kind sort by date, and `expired` lists the oldest first.
    surplus = [name for name in too_old if name in local]
    for name in surplus[:MAX_DELETED]:
        (directory / name).unlink()
    if left := surplus[MAX_DELETED:]:
        sys.stderr.write(f"backup-pull: {len(left)} old backups stay until the next runs\n")
    # The server warns too, but a server that is down warns nobody.
    kept = _believable((path.name for path in directory.iterdir()), now=now)
    problems = [staleness(kept, now=now), _strange(listed, remote)]
    return "; ".join(problem for problem in problems if problem) or None


def _strange(listed: Iterable[str], believable: set[str]) -> str | None:
    strange = sorted(name for name in listed if NAME.fullmatch(name) and name not in believable)
    if not strange:
        return None
    return f"{len(strange)} backups on the server are from the future, such as {strange[0]}"


def _believable(names: Iterable[str], *, now: datetime) -> set[str]:
    """The backups among `names` that can have been made by now."""
    latest = now + CLOCK_TOLERANCE
    return {name for name in names if (made := taken_at(name)) is not None and made <= latest}


def main(argv: Sequence[str]) -> int:
    parser = argparse.ArgumentParser(prog="backup-pull", description=__doc__)
    parser.add_argument("--host", required=True, help="the server, as `ssh` knows it")
    parser.add_argument("--from", dest="source", default=REMOTE_DIRECTORY)
    parser.add_argument("--to", type=Path, default=BACKUPS)
    options = parser.parse_args(argv)
    if not HOST.fullmatch(options.host) or not DIRECTORY.fullmatch(options.source):
        sys.stderr.write("backup-pull: give the server as host=<name>\n")
        return 1
    directory = options.to.expanduser()
    server = SshServer(host=options.host, directory=options.source)
    try:
        warning = pull(server, directory, now=datetime.now(UTC))
    except (PullError, RestoreError, OSError) as err:
        sys.stderr.write(f"backup-pull: {err}\n")
        return 1
    if warning is not None:
        sys.stderr.write(f"backup-pull: WARNING: {warning}\n")
        return 1
    sys.stdout.write(f"{directory} is up to date\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
