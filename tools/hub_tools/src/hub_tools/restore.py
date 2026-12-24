"""`make restore`: replace the data of an environment with a backup.

Decrypts here, where the private key is, and streams into the containers, on this machine or
through `docker --host ssh://...`. Docs: docs/runbooks/restore.md.
"""

import argparse
import sys
import tarfile
from collections.abc import Sequence
from pathlib import Path

from hub_backup import DOCUMENTS
from hub_tools.environment import Environment, RestoreError, environment, output_of
from hub_tools.restore_drill import compare_documents, drill, open_backup, restore_databases
from hub_tools.sops import SecretsError, identity_path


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
    with open_backup(archive, identity=identity) as backup:
        problems = restore_databases(backup, target.server)
        with backup.read(DOCUMENTS) as tar:
            target.write_documents(tar)
    with output_of(target.read_documents()) as tar:
        return problems + compare_documents(target.server.documents(), tar)


def restore(name: str, archive: Path, *, host: str) -> None:
    target, identity = environment(name, host=host), identity_path()
    target.require_ready()
    confirm(name, archive)
    # Prove the backup on a throwaway server before anything is deleted.
    problems = drill(archive, identity=identity).problems
    if problems:
        message = f"nothing was changed, the backup failed its drill: {'; '.join(problems)}"
        raise RestoreError(message)
    target.require_ready()  # the drill takes a while: a service may have come back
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
    sys.stdout.write(f"{options.env} now holds {options.backup.name}. Start its services again.\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
