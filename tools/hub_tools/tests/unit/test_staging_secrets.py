"""Rules of the staging secrets file that need no `sops`: names, values, what is encrypted."""

import base64
import re
from pathlib import Path
from typing import Any, Final

import pytest
import yaml
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from hub_tools import encrypted_secrets
from hub_tools.sops import SecretsError, read_recipients
from hub_tools.staging_secrets import (
    GENERATED,
    SIGNING_KEYS,
    generate,
    is_fully_encrypted,
    main,
    missing_names,
)

ROOT: Final = Path(__file__).parents[4]
COMPOSE: Final = ROOT / "deploy" / "compose" / "compose.yaml"
SECRETS: Final = ROOT / "deploy" / "secrets"
SEALED: Final = "ENC[AES256_GCM,data:AAAA,iv:AAAA,tag:AAAA,type:str]"
KHANH: Final = "age1" + "q" * 58
VPS: Final = "age1" + "p" * 58

# What Compose reads and the staging file does not hold, with the reason. A new variable is either
# generated or gets a line here.
NOT_A_SECRET: Final = {
    "HUB_POSTGRES_PORT": "port",
    "HUB_DB_NAME": "name",
    "HUB_DB_SERVICES": "list of names",
    "HUB_CORE_PUBLIC_ORIGIN": "public address",
    "HUB_CORE_ISSUER": "public address",
    "HUB_CORE_MFA_REQUIRED": "switch",
    "HUB_CORE_TELEGRAM_URL": "address inside the network",
    "HUB_REGISTRY_FILE": "file name",
    "HUB_GATEWAY_HTTP_PORT": "port",
    "HUB_GATEWAY_HTTPS_PORT": "port",
    "HUB_GATEWAY_DASHBOARD_PORT": "port",
    "HUB_TEMPORAL_UI_PORT": "port",
    "HUB_TRADING_WORKER_UID": "uid",
    "HUB_TRADING_WORKER_GID": "gid",
}
DEV_ONLY: Final = {
    "HUB_DEV_USERNAME": "staging creates its user with a typed password (P6 Task 3)",
    "HUB_DEV_PASSWORD": "staging creates its user with a typed password (P6 Task 3)",
}
NOT_ON_STAGING: Final = {
    "HUB_TELEGRAM_BOT_TOKEN": "third party, and telegram-bot does not run on staging",
    "HUB_TELEGRAM_CHAT_ID": "third party, and telegram-bot does not run on staging",
    "HUB_SERVICE_SECRET_TELEGRAM_BOT": "telegram-bot does not run on staging",
}
TRADING_SETTINGS: Final = "x-trading-settings"  # limits and rates, none of them secret


def sealed_document(**changes: Any) -> dict[str, Any]:
    document: dict[str, Any] = {
        "env": {"HUB_A": SEALED},
        SIGNING_KEYS: {"20261224T090000Z": SEALED},
        "sops": {"age": [{"recipient": KHANH, "enc": "..."}], "mac": SEALED},
    }
    return document | changes


def write_config(directory: Path, khanh: str, vps: str) -> Path:
    config = directory / ".sops.yaml"
    config.write_text(
        yaml.safe_dump({"recipients": {"khanh": khanh, "staging-vps": vps}}), encoding="utf-8"
    )
    return config


def test_an_empty_file_misses_every_secret() -> None:
    assert missing_names({}) == [*GENERATED, SIGNING_KEYS]


def test_only_what_the_file_lacks_is_missing() -> None:
    env = dict.fromkeys(GENERATED[1:], SEALED)

    assert missing_names({"env": env, SIGNING_KEYS: {"kid": SEALED}}) == [GENERATED[0]]


def test_generated_values_differ_and_need_no_quoting() -> None:
    values = {generate(name) for name in GENERATED}

    assert len(values) == len(GENERATED)
    assert all(re.fullmatch(r"[A-Za-z0-9_-]{43}", value) for value in values)


def test_the_mfa_key_is_32_bytes_in_base64url() -> None:
    assert len(base64.urlsafe_b64decode(generate("HUB_CORE_MFA_KEY") + "=")) == 32


def test_the_signing_key_is_an_rsa_private_key() -> None:
    pem = generate(SIGNING_KEYS).encode()

    key = serialization.load_pem_private_key(pem, password=None)

    assert isinstance(key, rsa.RSAPrivateKey)
    assert key.key_size == 2048


def test_every_secret_the_staging_compose_reads_is_generated() -> None:
    # `staging.yaml` does not exist yet (P6 Task 3): it is layered on this file, so what this one
    # reads is what staging needs. Add the overlay here when it exists.
    text = COMPOSE.read_text(encoding="utf-8")
    not_secret = set(yaml.safe_load(text)[TRADING_SETTINGS])
    # Both forms Compose fills in: `${HUB_X...}` and a key without a value.
    read = set(re.findall(r"\$\{?(HUB_\w+)", text))
    read |= set(re.findall(r"^\s+(HUB_\w+):\s*$", text, flags=re.MULTILINE))
    excluded = NOT_A_SECRET | DEV_ONLY | NOT_ON_STAGING

    assert read - not_secret - set(excluded) == set(GENERATED)
    assert set(excluded) <= read  # a line nobody needs any more has to go


def test_a_document_with_every_value_sealed_is_encrypted() -> None:
    assert is_fully_encrypted(sealed_document()) is True


@pytest.mark.parametrize(
    "changes",
    [
        {"env": {"HUB_A": "plain"}},
        {"env": {"HUB_A": ""}},  # sops leaves an empty value as it is
        {"env": {"HUB_A": 1}},
        {"env": {"HUB_A": [SEALED, "plain"]}},
        {"env": {"HUB_A": f"{SEALED} plain"}},
        {"note_unencrypted": "plain"},
        {"sops": None},
        {"sops": {"age": [], "mac": SEALED}},
        {"sops": {"age": [{"recipient": KHANH}], "mac": "plain"}},
    ],
)
def test_one_readable_value_means_not_encrypted(changes: dict[str, Any]) -> None:
    assert is_fully_encrypted(sealed_document(**changes)) is False


def test_plain_value_in_the_secrets_folder_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    good, bad = tmp_path / "good.enc.yaml", tmp_path / "bad.enc.yaml"
    good.write_text(yaml.safe_dump(sealed_document()), encoding="utf-8")
    bad.write_text(yaml.safe_dump(sealed_document(env={"HUB_A": "visible"})), encoding="utf-8")

    exit_code = encrypted_secrets.main([str(good), str(bad)])

    err = capsys.readouterr().err
    assert exit_code == 1
    assert "bad.enc.yaml" in err
    assert "good.enc.yaml" not in err
    assert "visible" not in err


@pytest.mark.parametrize(
    ("name", "text"),
    [
        ("notes.txt", "anything"),
        ("staging.yaml", yaml.safe_dump(sealed_document())),  # only *.enc.yaml belongs there
        ("a.enc.yaml", yaml.safe_dump(sealed_document()) + "# the old password was x\n"),
        ("a.enc.yaml", "env: [unclosed"),
        ("a.enc.yaml", ""),
        ("a.enc.yaml", yaml.safe_dump(sealed_document()) + "---\nenv: plain\n"),
        # The second `env` hides the first from a YAML parser, not from a reader of the repository.
        ("a.enc.yaml", "env:\n  HUB_A: visible\n" + yaml.safe_dump(sealed_document())),
    ],
)
def test_other_ways_to_leave_plain_text_are_refused(tmp_path: Path, name: str, text: str) -> None:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")

    assert encrypted_secrets.main([str(path)]) == 1


def test_everything_committed_in_the_secrets_folder_is_encrypted() -> None:
    files = [str(path) for path in SECRETS.rglob("*") if path.is_file()]

    assert encrypted_secrets.main(files) == 0


def test_both_recipients_are_read_by_name(tmp_path: Path) -> None:
    config = write_config(tmp_path, KHANH, VPS)

    assert read_recipients(config) == {"khanh": KHANH, "staging-vps": VPS}


@pytest.mark.parametrize(
    ("khanh", "vps", "expected"),
    [
        ("", VPS, "khanh"),
        (KHANH, "", "staging-vps"),
        (KHANH, KHANH, "same key"),
        ("AGE-SECRET-" + "KEY-1" + "Q" * 58, VPS, "khanh"),
        (KHANH[:-1], VPS, "khanh"),
    ],
)
def test_a_missing_or_wrong_recipient_is_named(
    tmp_path: Path, khanh: str, vps: str, expected: str
) -> None:
    config = write_config(tmp_path, khanh, vps)

    with pytest.raises(SecretsError, match=expected) as err:
        read_recipients(config)

    assert "SECRET" not in str(err.value)


def test_without_recipients_nothing_is_generated(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config = write_config(tmp_path, "", "")
    target = tmp_path / "staging.enc.yaml"

    exit_code = main(["--config", str(config), "--target", str(target)])

    err = capsys.readouterr().err
    assert exit_code == 1
    assert "make age-key" in err
    assert "khanh" in err
    assert "staging-vps" in err
    assert not target.exists()


def test_the_repository_config_encrypts_for_exactly_the_named_recipients() -> None:
    config = yaml.safe_load((ROOT / ".sops.yaml").read_text(encoding="utf-8"))

    [rule] = config["creation_rules"]

    assert rule["key_groups"] == [{"age": list(config["recipients"].values())}]
    assert re.search(rule["path_regex"], "deploy/secrets/staging.enc.yaml")
