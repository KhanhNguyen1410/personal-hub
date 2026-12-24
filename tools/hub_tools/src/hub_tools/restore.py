"""`make restore`: replace the data of an environment with a backup.

Decrypts here, where the private key is, and streams into the containers, on this machine or
through `docker --host ssh://...`. Docs: docs/runbooks/restore.md.
"""

import argparse
import re
import sys
import tarfile
from collections.abc import Sequence
from pathlib import Path
from typing import Final

from hub_backup import DOCUMENTS, RESTORE_MARK
from hub_deploy import MAINTENANCE_ON
from hub_tools.backup_pull import HOST, SSH_OPTIONS
from hub_tools.environment import Environment, RestoreError, environment, output_of, run_step
from hub_tools.restore_drill import compare_documents, drill, open_backup, restore_databases
from hub_tools.sops import SecretsError, identity_path
from hub_tools.staging import on_server

# Environments with a timer that starts services and makes backups by itself.
DEPLOYS_BY_ITSELF: Final = frozenset({"staging"})
SSH_ADDRESS: Final = re.compile(rf"ssh://{HOST.pattern}(:\d+)?")


def confirm(name: str, archive: Path) -> None:
    """Make the operator type which environment loses its data."""
    prompt = (
        f"This DELETES the databases of '{name}' and puts {archive.name} in their place.\n"
        f"Type the name of the environment to go on: "
    )
    try:
        typed = input(prompt)
    except EOFError:
        typed = ""
    if typed != name:
        message = "the name does not match, nothing was changed"
        raise RestoreError(message)


def overwrite(target: Environment, archive: Path, *, identity: Path) -> list[str]:
    """Restore into `target`, then compare what it holds now with the backup."""
    marked = f"SELECT EXISTS (SELECT FROM pg_database WHERE datname = '{RESTORE_MARK}')"
    if target.server.query("postgres", marked) != "t":
        target.server.query("postgres", f"CREATE DATABASE {RESTORE_MARK}")
    with open_backup(archive, identity=identity) as backup:
        problems = restore_databases(backup, target.server)
        with backup.read(DOCUMENTS) as tar:
            target.write_documents(tar)
    with output_of(target.read_documents()) as tar:
        problems += compare_documents(target.server.documents(), tar)
    if not problems:
        target.server.query("postgres", f"DROP DATABASE {RESTORE_MARK}")
    return problems


def require_maintenance(name: str, host: str) -> None:
    """Ask the server itself, over the same SSH that Docker goes through.

    Raises:
        RestoreError: it is not in maintenance, or did not say so.
    """
    if name not in DEPLOYS_BY_ITSELF:
        return
    if not SSH_ADDRESS.fullmatch(host):
        message = f"'{name}' is on a server: give it as host=ssh://<user>@<server>"
        raise RestoreError(message)
    # WATCH: container dừng hết chưa phải bằng chứng: timer deploy bật lại sau 2 phút, và timer
    # backup có thể dump database đang dở.
    status = run_step(["ssh", *SSH_OPTIONS, host, *on_server("status")])
    if MAINTENANCE_ON not in status.splitlines():
        message = f"'{name}' is not in maintenance: `make staging-maintenance` first"
        raise RestoreError(message)


def restore(name: str, archive: Path, *, host: str) -> None:
    target, identity = environment(name, host=host), identity_path()
    require_maintenance(name, host)
    target.require_ready()
    confirm(name, archive)
    # Prove the backup on a throwaway server before anything is deleted.
    problems = drill(archive, identity=identity).problems
    if problems:
        message = f"nothing was changed, the backup failed its drill: {'; '.join(problems)}"
        raise RestoreError(message)
    # The drill takes a while: the maintenance may be over and a service may have come back.
    require_maintenance(name, host)
    target.require_ready()
    problems = tuple(overwrite(target, archive, identity=identity))
    if problems:
        message = f"restored, but not equal to the backup: {'; '.join(problems)}"
        raise RestoreError(message)


def main(argv: Sequence[str]) -> int:
    parser = argparse.ArgumentParser(prog="restore", description=__doc__)
    parser.add_argument("--env", required=True, help="staging, dev, ...")
    parser.add_argument("--backup", type=Path, required=True)
    parser.add_argument("--host", default="", help="Docker address, e.g. ssh://user@server")
    options = parser.parse_args(argv)
    try:
        restore(options.env, options.backup, host=options.host)
    except (RestoreError, SecretsError, tarfile.TarError) as err:
        sys.stderr.write(f"restore: {err}\n")
        return 1
    after = "`make staging-reinstall`" if options.env in DEPLOYS_BY_ITSELF else "start its services"
    sys.stdout.write(f"{options.env} now holds {options.backup.name}. Next: {after}.\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
