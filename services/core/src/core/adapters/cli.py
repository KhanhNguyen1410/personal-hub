"""Operator commands: `python -m core.adapters.cli <command>`.

# JAVA≈: giống một `CommandLineRunner` chạy một lần rồi thoát, không phải endpoint HTTP.
"""

import argparse
import asyncio
import getpass
import os
import re
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncEngine

from core.adapters.db.service_clients import SqlServiceClientRepository
from core.adapters.db.users import SqlUserRepository
from core.adapters.keys.keyring import rotate
from core.adapters.passwords import Argon2Passwords
from core.application.ports import PasswordVerifier
from core.domain.errors import CoreError
from hub_common.db import DatabaseSettings, create_database_engine

# A generated secret is `secrets.token_urlsafe(32)` (43 characters); refuse anything weak.
MIN_CLIENT_SECRET_LENGTH = 32
CLIENT_ID_PATTERN = re.compile(r"[a-z0-9][a-z0-9-]{0,62}")


class CliError(CoreError):
    """Bad command-line input."""


@dataclass(frozen=True, slots=True, kw_only=True)
class NewUser:
    username: str
    password: str
    scopes: Sequence[str]


async def create_user(engine: AsyncEngine, user: NewUser, passwords: PasswordVerifier) -> None:
    """Create the user, or reset password and scopes if the name exists (safe to re-run)."""
    await SqlUserRepository(engine).upsert(
        username=user.username,
        password_hash=await passwords.hash(user.password),
        scopes=frozenset(user.scopes),
    )


@dataclass(frozen=True, slots=True, kw_only=True)
class NewClient:
    client_id: str
    secret: str
    scopes: Sequence[str]


async def create_client(
    engine: AsyncEngine, client: NewClient, passwords: PasswordVerifier
) -> None:
    """Create the service client, or replace its secret and scopes (safe to re-run)."""
    await SqlServiceClientRepository(engine).upsert(
        client_id=client.client_id,
        secret_hash=await passwords.hash(client.secret),
        scopes=frozenset(client.scopes),
    )


def ensure_keys(directory: Path) -> bool:
    """Create the first signing key when the directory has none. Returns True if it did."""
    if any(directory.glob("*.pem")):
        return False
    rotate(directory)
    return True


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="core.adapters.cli")
    commands = parser.add_subparsers(dest="command", required=True)

    user = commands.add_parser("create-user", help="create a user or reset its password")
    user.add_argument("--username")
    user.add_argument("--username-env", metavar="NAME", help="read the username from this variable")
    user.add_argument("--password-env", metavar="NAME", help="read the password from this variable")
    user.add_argument("--password-stdin", action="store_true")
    user.add_argument("--scope", action="append", default=[], dest="scopes")

    client = commands.add_parser("create-client", help="create a service client or reset it")
    client.add_argument("--client-id", required=True)
    client.add_argument(
        "--secret-env", required=True, metavar="NAME", help="read the secret from this variable"
    )
    client.add_argument("--scope", action="append", required=True, dest="scopes")

    for name, help_text in (
        ("rotate-keys", "add a signing key and drop the oldest"),
        ("ensure-keys", "create the first signing key if there is none"),
    ):
        keys = commands.add_parser(name, help=help_text)
        keys.add_argument("--dir", required=True, type=Path)
    return parser


def _from_env(name: str, environ: Mapping[str, str]) -> str:
    try:
        return environ[name]
    except KeyError as err:
        message = f"environment variable {name} is not set"
        raise CliError(message) from err


def read_credentials(args: argparse.Namespace, environ: Mapping[str, str]) -> tuple[str, str]:
    """Username and password from flags, variables, stdin or a prompt."""
    username = _from_env(args.username_env, environ) if args.username_env else args.username
    if not username:
        message = "give --username or --username-env"
        raise CliError(message)
    if args.password_env:
        password = _from_env(args.password_env, environ)
    elif args.password_stdin:
        password = sys.stdin.readline().rstrip("\n")
    else:
        # WATCH: không nhận mật khẩu qua tham số dòng lệnh: nó hiện trong `ps` và shell history.
        password = getpass.getpass("Password: ")
    if not password:
        message = "password is empty"
        raise CliError(message)
    return username, password


def read_new_client(args: argparse.Namespace, environ: Mapping[str, str]) -> NewClient:
    """The client to create, with its secret read from the named variable."""
    if not CLIENT_ID_PATTERN.fullmatch(args.client_id):
        message = "client id must be lowercase letters, digits and '-'"
        raise CliError(message)
    secret = _from_env(args.secret_env, environ)
    # WATCH: không in secret, kể cả khi báo lỗi; chỉ nói tên biến.
    if len(secret) < MIN_CLIENT_SECRET_LENGTH:
        message = f"{args.secret_env} is shorter than {MIN_CLIENT_SECRET_LENGTH} characters"
        raise CliError(message)
    return NewClient(client_id=args.client_id, secret=secret, scopes=args.scopes)


async def _run_create_client(args: argparse.Namespace, environ: Mapping[str, str]) -> None:
    new_client = read_new_client(args, environ)
    engine = create_database_engine(DatabaseSettings())
    try:
        await create_client(engine, new_client, Argon2Passwords())
    finally:
        await engine.dispose()
    print(f"client {new_client.client_id} is ready")  # noqa: T201 - this is a CLI


async def _run_create_user(args: argparse.Namespace, environ: Mapping[str, str]) -> None:
    username, password = read_credentials(args, environ)
    engine = create_database_engine(DatabaseSettings())
    try:
        new_user = NewUser(username=username, password=password, scopes=args.scopes)
        await create_user(engine, new_user, Argon2Passwords())
    finally:
        await engine.dispose()
    print(f"user {username} is ready")  # noqa: T201 - this is a CLI


def main(argv: Sequence[str] | None = None, environ: Mapping[str, str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    environ = os.environ if environ is None else environ
    try:
        if args.command == "create-user":
            asyncio.run(_run_create_user(args, environ))
        elif args.command == "create-client":
            asyncio.run(_run_create_client(args, environ))
        elif args.command == "rotate-keys":
            print(f"new signing key {rotate(args.dir)}")  # noqa: T201
        else:
            created = ensure_keys(args.dir)
            print("created the first signing key" if created else "signing keys exist")  # noqa: T201
    except CoreError as err:
        print(f"error: {err}", file=sys.stderr)  # noqa: T201
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
