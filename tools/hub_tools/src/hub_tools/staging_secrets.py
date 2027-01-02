"""`make staging-secrets`: generate the secrets of staging straight into an encrypted file.

The file has two sections: `env` (variables of the Compose stack) and `core_signing_keys` (one PEM
per `kid`). Values exist only in this process and in the stdin of `sops`; only names are printed.
"""

import argparse
import json
import re
import secrets
import sys
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta
from getpass import getpass
from pathlib import Path
from typing import Any, Final

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from hub_tools.sops import SecretsError, SopsFile, read_recipients, recipients_of

ENV: Final = "env"
SIGNING_KEYS: Final = "core_signing_keys"
# What the staging stack reads (deploy/compose/compose.yaml). `telegram-bot` does not run there.
GENERATED: Final = (
    "HUB_POSTGRES_SUPERUSER_PASSWORD",
    "HUB_DB_PASSWORD_CORE",
    "HUB_DB_PASSWORD_LEARNING",
    "HUB_DB_PASSWORD_TRADING",
    "HUB_DB_PASSWORD_OPS",
    "HUB_DB_PASSWORD_TEMPORAL",
    "HUB_CORE_MFA_KEY",
    "HUB_SERVICE_SECRET_LEARNING_WORKER",
    "HUB_SERVICE_SECRET_TRADING_WORKER",
    "HUB_SERVICE_SECRET_OPS_WORKER",
)
SECRET_BYTES: Final = 32  # core requires exactly this for the 2FA key
RSA_KEY_SIZE: Final = 2048
RSA_PUBLIC_EXPONENT: Final = 65537
KID_FORMAT: Final = "%Y%m%dT%H%M%SZ"  # as core names its keys: the newest one signs
KEPT_SIGNING_KEYS: Final = 2  # the previous one still verifies the tokens already issued
VARIABLE: Final = re.compile(r"HUB_[A-Z0-9_]+")
SEALED: Final = re.compile(r"ENC\[AES256_GCM,data:[^,\]]+,iv:[^,\]]+,tag:[^,\]]+,type:\w+\]")


def missing_names(encrypted: Mapping[str, Any]) -> list[str]:
    """What the file does not hold yet. Names are readable without any key."""
    env = encrypted.get(ENV) or {}
    missing = [name for name in GENERATED if name not in env]
    return missing if encrypted.get(SIGNING_KEYS) else [*missing, SIGNING_KEYS]


def generate(name: str) -> str:
    """A new random value: a PEM for the signing keys, 32 bytes in base64url for the rest."""
    if name != SIGNING_KEYS:
        return secrets.token_urlsafe(SECRET_BYTES)
    key = rsa.generate_private_key(public_exponent=RSA_PUBLIC_EXPONENT, key_size=RSA_KEY_SIZE)
    return key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()


def is_fully_encrypted(document: Mapping[str, Any]) -> bool:
    """Whether `document` is a sops file for age keys without a single readable value."""
    metadata = document.get("sops")
    if not isinstance(metadata, Mapping) or not metadata.get("age"):
        return False
    values = [value for name, value in document.items() if name != "sops"]
    return bool(values) and all(_is_sealed(value) for value in [*values, metadata.get("mac")])


def _is_sealed(value: object) -> bool:
    if isinstance(value, Mapping):
        return all(_is_sealed(item) for item in value.values())
    if isinstance(value, list):
        return all(_is_sealed(item) for item in value)
    return isinstance(value, str) and SEALED.fullmatch(value) is not None


def _next_kid(existing: Sequence[str]) -> str:
    """The time now, but always later than every existing key: the greatest `kid` signs."""
    now = datetime.now(UTC)
    if existing:
        newest = datetime.strptime(max(existing), KID_FORMAT).replace(tzinfo=UTC)
        now = max(now, newest + timedelta(seconds=1))
    return now.strftime(KID_FORMAT)


def _create(file: SopsFile, recipients: set[str]) -> None:
    clear = {
        ENV: {name: generate(name) for name in GENERATED},
        SIGNING_KEYS: {_next_kid([]): generate(SIGNING_KEYS)},
    }
    file.target.parent.mkdir(parents=True, exist_ok=True)
    encrypted = file.encrypt(json.dumps(clear))
    # Encrypted already, so a temporary file is fine; a half-written target would not be.
    partial = file.target.with_suffix(".partial")
    partial.write_text(encrypted, encoding="utf-8")
    created = SopsFile(config=file.config, target=partial).read()
    if not is_fully_encrypted(created) or recipients_of(created) != recipients:
        partial.unlink()
        message = "sops did not encrypt every value for both recipients; check .sops.yaml"
        raise SecretsError(message)
    partial.replace(file.target)


def _renew(file: SopsFile, name: str) -> None:
    """Give `name` a new value; for the signing keys, add one and drop the oldest."""
    if name != SIGNING_KEYS:
        file.set([ENV, name], json.dumps(generate(name)))
        return
    kids = sorted(file.read().get(SIGNING_KEYS) or {})
    file.set([SIGNING_KEYS, _next_kid(kids)], json.dumps(generate(name)))
    for old in kids[: -(KEPT_SIGNING_KEYS - 1)]:
        file.unset([SIGNING_KEYS, old])


def _enter(file: SopsFile, name: str) -> None:
    if not VARIABLE.fullmatch(name) or name in GENERATED:
        message = f"{name} is not a variable to type in; generated ones are renewed with rotate="
        raise SecretsError(message)
    value = getpass(f"{name} (not shown): ")
    if not value:
        message = "nothing was typed"
        raise SecretsError(message)
    file.set([ENV, name], json.dumps(value))


def _parse(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="hub_tools.staging_secrets")
    parser.add_argument("--config", type=Path, default=Path(".sops.yaml"))
    parser.add_argument("--target", type=Path, default=Path("deploy/secrets/staging.enc.yaml"))
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--rotate", nargs="+", metavar="NAME", choices=[*GENERATED, SIGNING_KEYS])
    action.add_argument("--enter", metavar="NAME", help="type in a secret from a third party")
    action.add_argument("--update-recipients", action="store_true")
    return parser.parse_args(argv)


def _run(args: argparse.Namespace) -> list[str]:
    """Do what was asked and return the lines to print."""
    file = SopsFile(config=args.config, target=args.target)
    recipients = set(read_recipients(args.config).values())
    document = file.read()
    if not document:
        if args.rotate or args.enter or args.update_recipients:
            message = f"{args.target} does not exist yet; run `make staging-secrets` first"
            raise SecretsError(message)
        _create(file, recipients)
        return [f"generated {name}" for name in (*GENERATED, SIGNING_KEYS)]
    if args.update_recipients:
        file.update_recipients()
        return ["encrypted for the recipients in .sops.yaml"]
    if recipients_of(document) != recipients:
        message = "the file has other recipients than .sops.yaml; run `make staging-recipients`"
        raise SecretsError(message)
    if args.enter:
        _enter(file, args.enter)
        return [f"stored {args.enter}"]
    names = args.rotate or missing_names(document)
    for name in names:
        _renew(file, name)
    return [f"generated {name}" for name in names] or ["nothing is missing, every value is kept"]


def main(argv: Sequence[str]) -> int:
    args = _parse(argv)
    try:
        lines = _run(args)
    except SecretsError as err:
        sys.stderr.write(f"staging secrets: {err}\n")
        return 1
    sys.stdout.write("\n".join(lines) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
