"""`make orphan-files`: uploaded files that no row in `learning.documents` points to (ADR-008)."""

import argparse
import re
import sys
from collections.abc import Collection, Iterable, Sequence
from typing import Final

from hub_tools.environment import SETTLED_MINUTES, RestoreError, environment

KEY: Final = re.compile(r"[0-9a-f]{32}")  # as `LocalStorage` names its files


def find_orphans(files: Iterable[str], known: Collection[str]) -> list[str]:
    return sorted(name for name in files if KEY.fullmatch(name) and name not in known)


def main(argv: Sequence[str]) -> int:
    parser = argparse.ArgumentParser(prog="orphan-files", description=__doc__)
    parser.add_argument("--env", required=True, help="staging, dev, ...")
    parser.add_argument("--host", default="", help="Docker address, e.g. ssh://user@server")
    parser.add_argument("--delete", action="store_true", help="delete them instead of listing")
    options = parser.parse_args(argv)
    try:
        target = environment(options.env, host=options.host)
        # WATCH: đọc danh sách file trước, dòng DB sau: file mới upload xong giữa hai lần đọc không
        # bao giờ bị coi là mồ côi. `files()` còn bỏ qua file chưa đủ một giờ tuổi.
        files = target.files()
        orphans = find_orphans(files, target.server.documents())
        if options.delete:
            target.delete_files(orphans)
    except RestoreError as err:
        sys.stderr.write(f"orphan-files: {err}\n")
        return 1
    action = "deleted" if options.delete else "found, nothing deleted"
    sys.stdout.write("".join(f"{name}\n" for name in orphans))
    sys.stdout.write(
        f"{len(orphans)} of {len(files)} files are orphans ({action}); "
        f"files less than {SETTLED_MINUTES} minutes old are not counted\n"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
