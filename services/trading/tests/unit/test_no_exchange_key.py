"""ADR-019: nothing here can sign a request or place a real order; no test calls Bybit."""

import re
import socket
from pathlib import Path
from typing import Any

import httpx
import pytest
import yaml
from bybit_fixtures import FIXTURE_DIR, SOURCES, fixture_names, fixture_source

ROOT = Path(__file__).parents[4]
SOURCE = ROOT / "services" / "trading" / "src" / "trading"
COMPOSE_DIR = ROOT / "deploy" / "compose"
FORBIDDEN_CODE = (
    "x-bapi",
    "hmac",
    "api_secret",
    "/v5/order",
    "order/create",
    "/v5/position",
    "/v5/account",
    "api-testnet",
    "/run/secrets",
)
SIGNATURE_SHAPE = re.compile(r"(?<![0-9a-fA-F])[0-9a-fA-F]{64}(?![0-9a-fA-F])")
FORBIDDEN_FIXTURE_TEXT = ("X-BAPI-", "apiKey", "userId")


def code_of(path: Path) -> str:
    """The file without its comment lines: a workflow comment still explains a Bybit quirk."""
    lines = path.read_text(encoding="utf-8").lower().splitlines()
    return "\n".join(line for line in lines if not line.lstrip().startswith("#"))


def test_the_source_has_no_key_signature_or_order_endpoint() -> None:
    files = sorted(SOURCE.rglob("*.py"))
    found = {
        (path.name, word) for path in files for word in FORBIDDEN_CODE if word in code_of(path)
    }

    assert files
    assert found == set()


def test_every_exchange_path_in_the_source_is_public_market_data() -> None:
    text = "\n".join(path.read_text(encoding="utf-8") for path in SOURCE.rglob("*.py"))
    paths = set(re.findall(r"/v5/[\w/-]+", text))

    assert paths
    assert {path for path in paths if not path.startswith("/v5/market/")} == set()


@pytest.mark.parametrize("name", ["compose.yaml", "observability.yaml", "obs-smoke.yaml"])
def test_no_compose_file_has_an_exchange_secret_or_key(name: str) -> None:
    text = (COMPOSE_DIR / name).read_text(encoding="utf-8").lower()

    assert "bybit_api" not in text


def test_no_trading_service_mounts_a_secret() -> None:
    compose: dict[str, Any] = yaml.safe_load(
        (COMPOSE_DIR / "compose.yaml").read_text(encoding="utf-8")
    )

    assert "secrets" not in compose
    assert [name for name, service in compose["services"].items() if service.get("secrets")] == []


def test_pytest_blocks_real_bybit_hosts() -> None:
    for host in ("api.bybit.com", "api-testnet.bybit.com"):
        with pytest.raises(OSError, match="real exchange"):
            socket.getaddrinfo(host, 443)


async def test_httpx_to_bybit_is_blocked_even_without_a_mock() -> None:
    async with httpx.AsyncClient() as http:
        with pytest.raises(httpx.ConnectError):
            await http.get("https://api.bybit.com/v5/market/time")


def test_fixtures_contain_no_secrets() -> None:
    for path in FIXTURE_DIR.glob("*.json"):
        text = path.read_text(encoding="utf-8")
        assert not any(word in text for word in FORBIDDEN_FIXTURE_TEXT), path.name
        assert SIGNATURE_SHAPE.search(text) is None, path.name


@pytest.mark.parametrize("name", fixture_names())
def test_every_fixture_was_recorded_from_the_exchange(name: str) -> None:
    assert fixture_source(name) in SOURCES
