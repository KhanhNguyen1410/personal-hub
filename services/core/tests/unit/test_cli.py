"""Operator commands that need no database."""

import argparse
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
from sqlalchemy.ext.asyncio import create_async_engine

from core.adapters.cli import (
    CliError,
    alert_channels,
    build_parser,
    main,
    read_credentials,
    read_new_client,
)
from core.adapters.keys.keyring import rotate
from core.settings import CoreSettings


def test_ensure_keys_creates_the_first_key_only_once(tmp_path: Path) -> None:
    assert main(["ensure-keys", "--dir", str(tmp_path)]) == 0
    first = sorted(tmp_path.glob("*.pem"))

    assert main(["ensure-keys", "--dir", str(tmp_path)]) == 0

    assert len(first) == 1
    assert sorted(tmp_path.glob("*.pem")) == first


def test_rotate_keys_adds_a_key(tmp_path: Path) -> None:
    rotate(tmp_path, now=datetime(2020, 1, 1, tzinfo=UTC))

    assert main(["rotate-keys", "--dir", str(tmp_path)]) == 0

    assert len(list(tmp_path.glob("*.pem"))) == 2


def parse(*argv: str) -> argparse.Namespace:
    return build_parser().parse_args(["create-user", *argv])


def test_credentials_come_from_named_environment_variables() -> None:
    args = parse("--username-env", "U", "--password-env", "P")

    assert read_credentials(args, {"U": "khanh", "P": "secret"}) == ("khanh", "secret")


def test_missing_environment_variable_is_a_clear_error() -> None:
    args = parse("--username-env", "U", "--password-env", "P")

    with pytest.raises(CliError, match="P is not set"):
        read_credentials(args, {"U": "khanh"})


def test_username_is_required() -> None:
    with pytest.raises(CliError, match="--username"):
        read_credentials(parse("--password-env", "P"), {"P": "x"})


def test_empty_password_is_rejected() -> None:
    with pytest.raises(CliError, match="empty"):
        read_credentials(parse("--username", "k", "--password-env", "P"), {"P": ""})


def test_cli_error_exits_with_code_2_and_no_traceback(
    capsys: pytest.CaptureFixture[str],
) -> None:
    code = main(
        ["create-user", "--username-env", "U", "--password-env", "P"],
        environ={},
    )

    assert code == 2
    assert "U is not set" in capsys.readouterr().err


def client_args(*argv: str) -> argparse.Namespace:
    return build_parser().parse_args(["create-client", *argv])


GOOD_SECRET = "x" * 43


def test_create_client_reads_secret_and_scopes() -> None:
    args = client_args(
        "--client-id", "telegram-bot", "--secret-env", "S", "--scope", "a", "--scope", "b"
    )

    new = read_new_client(args, {"S": GOOD_SECRET})

    assert (new.client_id, list(new.scopes)) == ("telegram-bot", ["a", "b"])
    assert new.secret == GOOD_SECRET


def test_short_client_secret_is_rejected_without_echoing_it() -> None:
    args = client_args("--client-id", "bot", "--secret-env", "S", "--scope", "a")

    with pytest.raises(CliError, match="S is shorter") as err:
        read_new_client(args, {"S": "tiny-secret"})

    assert "tiny-secret" not in str(err.value)


@pytest.mark.parametrize("client_id", ["Bot", "bot/../x", "bot_x", ""])
def test_odd_client_id_is_rejected(client_id: str) -> None:
    args = client_args("--client-id", client_id, "--secret-env", "S", "--scope", "a")

    with pytest.raises(CliError, match="client id"):
        read_new_client(args, {"S": GOOD_SECRET})


def test_create_client_needs_a_scope() -> None:
    with pytest.raises(SystemExit):
        client_args("--client-id", "bot", "--secret-env", "S")


def test_request_approval_defaults_to_two_minutes() -> None:
    args = build_parser().parse_args(["request-approval", "--title", "Thử"])

    assert (args.title, args.ttl_seconds, args.resend) == ("Thử", 120, None)


async def test_request_approval_without_telegram_stores_in_the_hub_only() -> None:
    # The e2e stack runs no telegram-bot: the approval must still reach the Hub.
    settings = CoreSettings(
        public_origin="https://h", issuer="https://h/api/core", mfa_required=False
    )
    engine = create_async_engine("postgresql+asyncpg://u:p@localhost/db")
    async with httpx.AsyncClient() as http:
        channels = alert_channels(settings, engine, http)

    assert [type(channel).__name__ for channel in channels] == ["DbNotifier"]
