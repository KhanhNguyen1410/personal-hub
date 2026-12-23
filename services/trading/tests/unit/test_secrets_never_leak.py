"""Review Focus 5: key, secret and signature never reach repr, logs or fixtures."""

import logging
import re
import socket
from pathlib import Path

import httpx
import pytest
import respx
from bybit_fixtures import FIXTURE_DIR, SOURCES, fixture_names, fixture_source
from bybit_stub import TEST_KEY, TEST_SECRET
from pydantic import ValidationError

from trading.adapters.bybit.client import BybitClient
from trading.adapters.bybit.exchange import BybitExchange
from trading.secrets import BybitCredentials
from trading.settings import TradingSettings

KEY, SECRET = TEST_KEY, TEST_SECRET
BASE = "https://api-testnet.bybit.com"
SIGNATURE_SHAPE = re.compile(r"(?<![0-9a-fA-F])[0-9a-fA-F]{64}(?![0-9a-fA-F])")
FORBIDDEN_TEXT = ("X-BAPI-", "apiKey", "userId")


def write_secrets(directory: Path) -> BybitCredentials:
    for name, value in (("api_key", KEY), ("api_secret", SECRET)):
        (directory / f"bybit_{name}").write_text(value, encoding="utf-8")
    return BybitCredentials(_secrets_dir=directory)


def test_credentials_repr_hides_values(tmp_path: Path) -> None:
    credentials = write_secrets(tmp_path)

    text = f"{credentials!r} {credentials!s} {credentials.model_dump()}"

    assert not any(value in text for value in (KEY, SECRET))
    assert credentials.api_key.get_secret_value() == KEY


def test_credentials_ignore_environment_variables(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("BYBIT_API_KEY", "from-env")
    monkeypatch.setenv("API_KEY", "from-env")
    credentials = write_secrets(tmp_path)

    assert credentials.api_key.get_secret_value() == KEY


@respx.mock
async def test_logged_errors_contain_no_key_secret_or_signature(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    client = BybitClient(TradingSettings(), write_secrets(tmp_path))
    exchange = BybitExchange(client)
    respx.get(f"{BASE}/v5/account/wallet-balance").mock(side_effect=httpx.ReadTimeout("slow"))

    with caplog.at_level(logging.DEBUG):
        try:
            await exchange.equity()
        except Exception:
            logging.getLogger("t").exception("failed")
    signature = respx.calls[0].request.headers["X-BAPI-SIGN"]
    await client.aclose()

    text = caplog.text + repr(caplog.records)
    assert "failed" in text
    assert not any(v in text for v in (KEY, SECRET, signature))


def test_pytest_blocks_real_bybit_hosts() -> None:
    for host in ("api.bybit.com", "api-testnet.bybit.com"):
        with pytest.raises(OSError, match="real exchange"):
            socket.getaddrinfo(host, 443)


async def test_httpx_to_bybit_is_blocked_even_without_a_mock() -> None:
    async with httpx.AsyncClient() as http:
        with pytest.raises(httpx.ConnectError):
            await http.get(f"{BASE}/v5/market/time")


def test_fixtures_contain_no_secrets() -> None:
    for path in FIXTURE_DIR.glob("*.json"):
        text = path.read_text(encoding="utf-8")
        assert not any(word in text for word in FORBIDDEN_TEXT), path.name
        assert SIGNATURE_SHAPE.search(text) is None, path.name


@pytest.mark.parametrize("name", fixture_names())
def test_every_fixture_was_recorded_from_the_testnet(name: str) -> None:
    assert fixture_source(name) in SOURCES


@pytest.mark.parametrize("missing", ["bybit_api_key", "bybit_api_secret"])
def test_credentials_with_a_missing_file_do_not_echo_the_other_secret(
    tmp_path: Path, missing: str
) -> None:
    values = {"bybit_api_key": KEY, "bybit_api_secret": SECRET}
    for name, value in values.items():
        if name != missing:
            (tmp_path / name).write_text(value, encoding="utf-8")

    with pytest.raises(ValidationError) as caught:
        BybitCredentials(_secrets_dir=tmp_path)

    text = f"{caught.value!s} {caught.value!r}"
    assert missing in text
    assert not any(v in text for v in (KEY, SECRET))
