"""Write the manifest of a release: the commit and the digest of every image it runs.

CI calls this once every image is in the registry, with their digests as JSON in `DIGESTS`.
Standard library only: the job that runs it may write packages, so it installs nothing.
"""

import json
import os
import re
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Final

REGISTRY: Final = "ghcr.io/khanhnguyen1410"
IMAGES: Final = ("core", "learning", "trading", "ops", "telegram-bot", "web", "landing")
DIGEST: Final = re.compile(r"sha256:[0-9a-f]{64}")
COMMIT: Final = re.compile(r"[0-9a-f]{40}")


class ReleaseError(Exception):
    """The release is incomplete or names something that can change later."""


def build_manifest(sha: str, digests: Mapping[str, str]) -> dict[str, Any]:
    """The manifest of the release built from commit `sha`.

    Raises:
        ReleaseError: `sha` is not a full commit id, an image is missing or unknown, or a digest
            is not one.
    """
    if not COMMIT.fullmatch(sha):
        message = f"not a full commit id: {sha!r}"
        raise ReleaseError(message)
    if set(digests) != set(IMAGES):
        message = f"images missing or unknown: {sorted(set(digests) ^ set(IMAGES))}"
        raise ReleaseError(message)
    # LEARN: tag có thể trỏ sang image khác bất cứ lúc nào; digest là hash của chính nội dung.
    # JAVA≈: ghim dependency bằng checksum thay vì version SNAPSHOT.
    bad = [name for name in IMAGES if not DIGEST.fullmatch(digests[name])]
    if bad:
        message = f"no valid digest for: {bad}"
        raise ReleaseError(message)
    images = {name: f"{REGISTRY}/personal-hub-{name}@{digests[name]}" for name in IMAGES}
    return {"version": 1, "commit": sha, "images": images}


def _read_digests(raw: str) -> dict[str, str]:
    try:
        document = json.loads(raw)
    except json.JSONDecodeError as err:
        message = f"DIGESTS is not JSON: {err}"
        raise ReleaseError(message) from err
    if not isinstance(document, dict):
        message = "DIGESTS is not a JSON object"
        raise ReleaseError(message)
    return {str(name): str(digest) for name, digest in document.items()}


def main(argv: Sequence[str], env: Mapping[str, str]) -> int:
    sha, target = argv
    try:
        manifest = build_manifest(sha, _read_digests(env.get("DIGESTS", "")))
    except ReleaseError as err:
        sys.stderr.write(f"release manifest: {err}\n")
        return 1
    Path(target).write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:], os.environ))
