"""`make staging-status`, `rollback`, `staging-maintenance`...: run hub_deploy over SSH.

The server decides everything (`deploy/host/hub_deploy.py`); this only passes the command on.
"""

import argparse
import re
import subprocess
import sys
from collections.abc import Sequence
from typing import Final

from hub_tools.backup_pull import HOST, SSH_OPTIONS

DEFAULT_HOST: Final = "hub-staging"  # the name of the server in Tailscale; host=<name> for another
SCRIPT: Final = "/usr/local/lib/hub/hub_deploy.py"
CONFIG: Final = "/etc/hub/deploy.toml"
COMMIT: Final = re.compile(r"[0-9a-f]{7,40}")
# A rollback says nothing for minutes; without this a dead connection would look the same.
KEEP_ALIVE: Final = ("-o", "ServerAliveInterval=15")


def _host(text: str) -> str:
    if not HOST.fullmatch(text):
        message = "give the server as host=<name>"
        raise argparse.ArgumentTypeError(message)
    return text


def _commit(text: str) -> str:
    # WATCH: ssh ghép mọi tham số thành một chuỗi rồi đưa cho shell ở máy kia, nên phải kiểm chặt.
    if not COMMIT.fullmatch(text):
        message = "give the commit as to=<7 to 40 hex characters>"
        raise argparse.ArgumentTypeError(message)
    return text


def _parse(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="staging")
    parser.add_argument("--host", type=_host, default=DEFAULT_HOST)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("status")
    commands.add_parser("pause")
    commands.add_parser("resume").add_argument("--retry", action="store_true")
    commands.add_parser("maintenance")
    commands.add_parser("reinstall").add_argument("--no-migrate", action="store_true")
    commands.add_parser("rollback").add_argument("--to", type=_commit)
    return parser.parse_args(argv)


def on_server(*command: str) -> list[str]:
    """The command line on the server. The sudoers file of the server allows exactly these."""
    return ["sudo", "-n", "/usr/bin/python3", SCRIPT, "--config", CONFIG, *command]


def main(argv: Sequence[str]) -> int:
    """The exit code of the command on the server; 255 when ssh did not get there."""
    options = _parse(argv)
    remote = on_server(options.command)
    if options.command == "rollback" and options.to:
        remote += ["--to", options.to]
    if options.command == "resume" and options.retry:
        remote.append("--retry")
    if options.command == "reinstall" and options.no_migrate:
        remote.append("--no-migrate")
    # No timeout: a rollback takes as long as it takes, and the server has its own limits.
    command = ["ssh", *SSH_OPTIONS, *KEEP_ALIVE, options.host, *remote]
    return subprocess.run(command, check=False).returncode


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
