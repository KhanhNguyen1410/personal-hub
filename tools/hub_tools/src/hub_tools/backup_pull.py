"""`make backup-pull`: copy the backups of the server to this machine (spec §12.2).

Losing the server must not lose the backups. The copies stay encrypted.
"""

import argparse
import re
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Final, Protocol

from hub_backup import NAME, expired, staleness, verify
from hub_tools.environment import RestoreError, run_step
from hub_tools.restore_drill import BACKUPS

REMOTE_DIRECTORY: Final = "/var/lib/hub/backups"
# WATCH: tên máy bắt đầu bằng "-" sẽ được ssh hiểu là tuỳ chọn (ProxyCommand chạy lệnh tuỳ ý).
HOST: Final = re.compile(r"[A-Za-z0-9][\w.@-]*")
DIRECTORY: Final = re.compile(r"/[\w./-]*")
SSH_OPTIONS: Final = ("-o", "BatchMode=yes", "-o", "ConnectTimeout=15")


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
    """Fetch what is missing, check it, delete what is too old. Returns a warning about the age."""
    remote = {name for name in server.list() if NAME.fullmatch(name)}
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    local = {path.name for path in directory.iterdir()}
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
    for name in local.intersection(too_old):
        (directory / name).unlink()
    # The server warns too, but a server that is down warns nobody.
    return staleness((path.name for path in directory.iterdir()), now=now)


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
