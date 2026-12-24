"""Operator commands: `python -m core.adapters.cli <command>`.

# JAVA≈: giống một `CommandLineRunner` chạy một lần rồi thoát, không phải endpoint HTTP.
"""

import argparse
import asyncio
import getpass
import os
import re
import sys
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
from sqlalchemy.ext.asyncio import AsyncEngine

from core.adapters.db.approvals import SqlApprovalRepository
from core.adapters.db.notifications import SqlNotificationRepository
from core.adapters.db.service_clients import SqlServiceClientRepository
from core.adapters.db.users import SqlUserRepository
from core.adapters.keys.issuer import RsaAccessTokenIssuer
from core.adapters.keys.keyring import load_keyring, rotate
from core.adapters.mfa_cli import Console, enroll_mfa, reset_mfa
from core.adapters.notify.db import DbNotifier
from core.adapters.notify.fanout import FanoutNotifier
from core.adapters.notify.telegram import TelegramNotifier
from core.adapters.passwords import Argon2Passwords
from core.application.approvals import CreateApproval
from core.application.ports import Notifier, PasswordVerifier
from core.domain.approvals import NewApproval
from core.domain.errors import CoreError
from core.settings import CoreSettings
from hub_common.db import DatabaseSettings, create_database_engine
from hub_common.web.http_client import internal_client

SMOKE_TTL_SECONDS = 120
# What `request-approval` asks Telegram to show; the workflow id does not exist, so the wake-up
# signal after a decision is logged as not found (expected).
SMOKE_WORKFLOW_ID = "manual.cli"
CORE_SCOPES = frozenset({"telegram:send"})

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
        ("enroll-mfa", "set up 2FA: shows a QR code, asks for a code, prints recovery codes"),
        ("reset-mfa", "remove the 2FA device of a user who lost the phone"),
    ):
        mfa = commands.add_parser(name, help=help_text)
        mfa.add_argument("--username", required=True)

    approval = commands.add_parser(
        "request-approval", help="create a test approval and send it to Telegram"
    )
    approval.add_argument("--title", required=True)
    approval.add_argument("--ttl-seconds", type=int, default=SMOKE_TTL_SECONDS)
    approval.add_argument("--resend", type=uuid.UUID, metavar="ID", help="send this one again")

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


def _utc_now() -> datetime:
    return datetime.now(UTC)


def alert_channels(
    settings: CoreSettings, engine: AsyncEngine, http: httpx.AsyncClient
) -> list[Notifier]:
    """The Hub copy always; the Telegram copy when the bot runs (HUB_CORE_TELEGRAM_URL set)."""
    channels: list[Notifier] = [DbNotifier(SqlNotificationRepository(engine), _utc_now)]
    if settings.telegram_url:
        issuer = RsaAccessTokenIssuer(
            load_keyring(settings.keys_dir, strict_permissions=settings.strict_key_permissions),
            issuer=settings.issuer,
            clock=_utc_now,
        )
        channels.append(
            TelegramNotifier(
                http,
                settings.telegram_url,
                lambda: issuer.issue_service("core", CORE_SCOPES).token,
                timeout_seconds=settings.notify_timeout_seconds,
            )
        )
    return channels


async def _run_request_approval(args: argparse.Namespace) -> None:
    settings = CoreSettings()
    engine = create_database_engine(DatabaseSettings())
    try:
        async with internal_client() as http:
            channels = alert_channels(settings, engine, http)
            if len(channels) == 1:
                print("telegram: off (HUB_CORE_TELEGRAM_URL empty), Hub only")  # noqa: T201
            alerts = FanoutNotifier(channels)
            approvals = SqlApprovalRepository(engine)
            if args.resend:
                found = await approvals.get(args.resend)
                if found is None:
                    message = f"approval {args.resend} not found"
                    raise CliError(message)
                details = {"approval_id": str(found.id), "title": found.title}
                await alerts.notify("approval_requested", severity="info", details=details)
                approval = found
            else:
                create = CreateApproval(repository=approvals, clock=_utc_now, notifier=alerts)
                approval, _ = await create(_smoke_approval(args))
    finally:
        await engine.dispose()
    print(f"approval {approval.id} expires at {approval.expires_at.isoformat()}")  # noqa: T201


def _smoke_approval(args: argparse.Namespace) -> NewApproval:
    return NewApproval(
        kind="smoke",
        title=args.title,
        details={},
        workflow_id=SMOKE_WORKFLOW_ID,
        idempotency_key=f"cli:{uuid.uuid4()}",
        ttl=timedelta(seconds=args.ttl_seconds),
    )


async def _run_mfa(args: argparse.Namespace) -> None:
    run = enroll_mfa if args.command == "enroll-mfa" else reset_mfa
    settings = CoreSettings()
    engine = create_database_engine(DatabaseSettings())
    try:
        await run(engine, settings, args.username, Console(ask=_ask, out=sys.stdout))
    finally:
        await engine.dispose()


def _ask(prompt: str) -> str:
    try:
        return input(prompt)
    except EOFError as err:
        message = "no terminal to read the code from (run it without `-T`)"
        raise CliError(message) from err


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
        elif args.command in {"enroll-mfa", "reset-mfa"}:
            asyncio.run(_run_mfa(args))
        elif args.command == "request-approval":
            asyncio.run(_run_request_approval(args))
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
