"""Review Focus 5: key, secret, passphrase and signature never reach repr, logs or fixtures."""

import logging
import re
import socket
from pathlib import Path

import httpx
import pytest
import respx
from okx_fixtures import FIXTURE_DIR, SOURCES, fixture_names, fixture_source
from pydantic import ValidationError

from trading.adapters.okx.client import OkxClient
from trading.adapters.okx.exchange import OkxExchange
from trading.secrets import OkxCredentials
from trading.settings import TradingSettings

KEY, SECRET, PASSPHRASE = "AKIA-key-0123456789", "sec-value-9876543210", "pass-phrase-4242"
BASE = "https://openapi.okx.com"
SIGNATURE_SHAPE = re.compile(r"[A-Za-z0-9+/]{43}=")
FORBIDDEN_TEXT = ("OK-ACCESS-", "apiKey", "passphrase")


def write_secrets(directory: Path) -> OkxCredentials:
    for name, value in (("api_key", KEY), ("api_secret", SECRET), ("api_passphrase", PASSPHRASE)):
        (directory / f"okx_{name}").write_text(value, encoding="utf-8")
    return OkxCredentials(_secrets_dir=directory)


def test_credentials_repr_hides_values(tmp_path: Path) -> None:
    credentials = write_secrets(tmp_path)

    text = f"{credentials!r} {credentials!s} {credentials.model_dump()}"

    assert not any(value in text for value in (KEY, SECRET, PASSPHRASE))
    assert credentials.api_key.get_secret_value() == KEY


def test_credentials_ignore_environment_variables(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OKX_API_KEY", "from-env")
    monkeypatch.setenv("API_KEY", "from-env")
    credentials = write_secrets(tmp_path)

    assert credentials.api_key.get_secret_value() == KEY


@respx.mock
async def test_logged_errors_contain_no_key_secret_or_signature(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    client = OkxClient(TradingSettings(), write_secrets(tmp_path))
    exchange = OkxExchange(client)
    respx.get(f"{BASE}/api/v5/account/balance").mock(side_effect=httpx.ReadTimeout("slow"))
    request_signature = ""

    with caplog.at_level(logging.DEBUG):
        try:
            await exchange.equity()
        except Exception:
            logging.getLogger("t").exception("failed")
    request_signature = respx.calls[0].request.headers["OK-ACCESS-SIGN"]
    await client.aclose()

    text = caplog.text + repr(caplog.records)
    assert "failed" in text
    assert not any(v in text for v in (KEY, SECRET, PASSPHRASE, request_signature))


def test_pytest_blocks_real_okx_hosts() -> None:
    with pytest.raises(OSError, match="real exchange"):
        socket.getaddrinfo("www.okx.com", 443)
    with pytest.raises(OSError, match="real exchange"):
        socket.getaddrinfo("openapi.okx.com", 443)


async def test_httpx_to_okx_is_blocked_even_without_a_mock() -> None:
    async with httpx.AsyncClient() as http:
        with pytest.raises(httpx.ConnectError):
            await http.get(f"{BASE}/api/v5/public/time")


def test_fixtures_contain_no_secrets() -> None:
    for path in FIXTURE_DIR.glob("*.json"):
        text = path.read_text(encoding="utf-8")
        assert not any(word in text for word in FORBIDDEN_TEXT), path.name
        assert SIGNATURE_SHAPE.search(text) is None, path.name


@pytest.mark.parametrize("name", fixture_names())
def test_every_fixture_declares_where_it_came_from(name: str) -> None:
    assert fixture_source(name) in SOURCES


@pytest.mark.parametrize("missing", ["okx_api_key", "okx_api_secret", "okx_api_passphrase"])
def test_credentials_with_a_missing_file_do_not_echo_the_other_secrets(
    tmp_path: Path, missing: str
) -> None:
    values = {"okx_api_key": KEY, "okx_api_secret": SECRET, "okx_api_passphrase": PASSPHRASE}
    for name, value in values.items():
        if name != missing:
            (tmp_path / name).write_text(value, encoding="utf-8")

    with pytest.raises(ValidationError) as caught:
        OkxCredentials(_secrets_dir=tmp_path)

    text = f"{caught.value!s} {caught.value!r}"
    assert missing in text
    assert not any(v in text for v in (KEY, SECRET, PASSPHRASE))
