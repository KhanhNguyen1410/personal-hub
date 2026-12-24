"""Run the pinned `sops` image on one encrypted file.

Docker instead of an installed binary: the same version on every machine and in CI, nothing to
install. Clear text goes in through stdin and never into an argument (`ps` shows those) or a file.
"""

import os
import re
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

import yaml

SOPS_IMAGE: Final = (
    "ghcr.io/getsops/sops:v3.13.3-alpine"
    "@sha256:ae501277bf742f1662e0f881f43dd8fd6798b489a8058e921dbf6cda597140ea"
)
IDENTITY_ENV: Final = "SOPS_AGE_KEY_FILE"  # the variable sops itself reads
DEFAULT_IDENTITY: Final = Path("~/.config/sops/age/keys.txt")  # where sops looks on Linux
TIMEOUT_SECONDS: Final = 300  # the first run also pulls the image
# A classic X25519 key, or the longer post-quantum one that age-keygen makes by default.
PUBLIC_KEY: Final = re.compile(r"age1([0-9a-z]{58}|pq1[0-9a-z]{1000,})")
RECIPIENTS: Final = 2
SETUP_HINT: Final = (
    "Fill in the public keys in .sops.yaml. Your own comes from `make age-key`, the server's from "
    "age-keygen on the server. See docs/runbooks/rotate-secrets.md."
)


class SecretsError(Exception):
    """The secrets file cannot be created or changed. The message never holds a secret."""


def identity_path() -> Path:
    """Where the private age key of whoever runs this lives. Only its path is used here."""
    return Path(os.environ.get(IDENTITY_ENV) or DEFAULT_IDENTITY).expanduser().absolute()


def run_docker(args: Sequence[str], *, stdin: str = "") -> subprocess.CompletedProcess[str]:
    """Run `docker <args>`.

    Raises:
        SecretsError: Docker is missing, too slow, or the command failed.
    """
    try:
        return subprocess.run(
            ["docker", *args],
            input=stdin,
            check=True,
            capture_output=True,
            text=True,
            timeout=TIMEOUT_SECONDS,
        )
    except FileNotFoundError as err:
        message = "docker is not installed or not on PATH"
        raise SecretsError(message) from err
    except subprocess.TimeoutExpired as err:
        message = f"docker {args[0]} took longer than {TIMEOUT_SECONDS} s"
        raise SecretsError(message) from err
    except subprocess.CalledProcessError as err:
        message = f"docker {args[0]} failed: {err.stderr.strip()}"
        raise SecretsError(message) from err


def container_user() -> str:
    """Files written through a mount must belong to the caller, not to root."""
    return f"{os.getuid()}:{os.getgid()}"


def read_recipients(config: Path) -> dict[str, str]:
    """The public keys in `.sops.yaml`, by the name of who holds the private half.

    Raises:
        SecretsError: one is missing or not an age public key, or both are the same.
    """
    try:
        document = yaml.safe_load(config.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as err:
        message = f"cannot read {config}"
        raise SecretsError(message) from err
    recipients = document.get("recipients") if isinstance(document, dict) else None
    if not isinstance(recipients, dict) or len(recipients) != RECIPIENTS:
        message = f"{config} must name {RECIPIENTS} recipients. {SETUP_HINT}"
        raise SecretsError(message)
    # WATCH: không in giá trị sai: dán nhầm khoá riêng vào đây là chuyện dễ xảy ra.
    wrong = [name for name, key in recipients.items() if not PUBLIC_KEY.fullmatch(str(key or ""))]
    if wrong:
        message = f"no valid age public key for: {', '.join(wrong)}. {SETUP_HINT}"
        raise SecretsError(message)
    if len(set(recipients.values())) != RECIPIENTS:
        message = f"the recipients have the same key; each needs its own. {SETUP_HINT}"
        raise SecretsError(message)
    return dict(recipients)


@dataclass(frozen=True, slots=True, kw_only=True)
class SopsFile:
    """One encrypted file and the `.sops.yaml` that says who may read it."""

    config: Path
    target: Path

    def read(self) -> dict[str, Any]:
        """The file as it is: readable names, encrypted values. Empty when there is no file."""
        if not self.target.exists():
            return {}
        try:
            document = yaml.safe_load(self.target.read_text(encoding="utf-8"))
        except yaml.YAMLError as err:
            message = f"{self.target} is not valid YAML"
            raise SecretsError(message) from err
        if not isinstance(document, dict):
            message = f"{self.target} is not a sops file"
            raise SecretsError(message)
        return document

    def encrypt(self, clear_json: str) -> str:
        """`clear_json` as encrypted YAML. Needs only the public keys."""
        options = ("--input-type", "json", "--output-type", "yaml")
        result = self._sops(
            ["encrypt", "--filename-override", self._inside, *options],
            stdin=clear_json,
            identity=None,
        )
        return result.stdout

    def set(self, path: Sequence[str], value_json: str) -> None:
        """Set one value in place; every other line keeps its bytes, so the diff shows one name."""
        self._change(["set", "--value-stdin", self._inside, _index(path)], stdin=value_json)

    def unset(self, path: Sequence[str]) -> None:
        self._change(["unset", self._inside, _index(path)])

    def update_recipients(self) -> None:
        """Encrypt for the keys now in `.sops.yaml`, with a new data key."""
        self._change(["updatekeys", "--yes", self._inside])
        # LEARN: updatekeys chỉ gói lại data key cũ; người vừa bị gỡ có thể đã giữ data key đó, nên
        # phải tạo data key mới thì họ mới không đọc được các giá trị ghi từ nay về sau.
        self._change(["rotate", "--in-place", self._inside])

    @property
    def _inside(self) -> str:
        """The path the rule in `.sops.yaml` matches, whatever the real folder is."""
        return f"deploy/secrets/{self.target.name}"

    def _change(self, args: Sequence[str], *, stdin: str = "") -> None:
        identity = identity_path()
        if not identity.is_file():
            message = (
                f"changing {self.target.name} needs your private age key, and {identity} does not "
                f"exist (set {IDENTITY_ENV} if it is somewhere else)"
            )
            raise SecretsError(message)
        self._sops(args, stdin=stdin, identity=identity)

    def _sops(
        self, args: Sequence[str], *, stdin: str, identity: Path | None
    ) -> subprocess.CompletedProcess[str]:
        # WATCH: /tmp là tmpfs: nếu sops cần file tạm thì nó nằm trong RAM, không xuống đĩa.
        docker = ["run", "--rm", "-i", "--network", "none", "--tmpfs", "/tmp"]
        docker += ["--user", container_user(), "--workdir", "/work"]
        docker += ["-v", f"{self.config.absolute()}:/work/.sops.yaml:ro"]
        docker += ["-v", f"{self.target.parent.absolute()}:/work/deploy/secrets"]
        if identity is not None:
            docker += ["-v", f"{identity}:/age/keys.txt:ro", "-e", f"{IDENTITY_ENV}=/age/keys.txt"]
        return run_docker([*docker, SOPS_IMAGE, *args], stdin=stdin)


def _index(path: Sequence[str]) -> str:
    return "".join(f'["{part}"]' for part in path)


def recipients_of(document: Mapping[str, Any]) -> set[str]:
    """The public keys an encrypted document can be read with."""
    metadata = document.get("sops")
    entries = metadata.get("age") if isinstance(metadata, dict) else None
    return {entry["recipient"] for entry in entries or []}
