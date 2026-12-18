"""Operator commands that need no database."""

import argparse
from datetime import UTC, datetime
from pathlib import Path

import pytest

from core.adapters.cli import CliError, build_parser, main, read_credentials
from core.adapters.keys.keyring import rotate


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
