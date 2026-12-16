"""Create the local ``.env`` file from ``.env.example``."""

import sys
from pathlib import Path


def ensure_env_file(example: Path, target: Path) -> bool:
    """Copy ``example`` to ``target`` unless ``target`` already exists.

    Returns True only when this call created the file.
    """
    # Read first: a missing example must not leave an empty target behind.
    content = example.read_bytes()
    try:
        # LEARN: mode "x" kiểm tra và tạo file trong một thao tác atomic.
        # JAVA≈: Files.createFile, ném FileAlreadyExistsException.
        with target.open("xb") as handle:
            handle.write(content)
    except FileExistsError:
        return False
    return True


def main() -> int:
    created = ensure_env_file(Path(".env.example"), Path(".env"))
    sys.stdout.write(".env created\n" if created else ".env already exists, left untouched\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
