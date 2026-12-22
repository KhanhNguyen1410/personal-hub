"""`record-fixtures`: what it writes, what it strips and when it refuses to write."""

import json
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx
from okx_fixtures import SOURCE_KEY, fixture_names
from okx_replay import BASE, TEST_PASSPHRASE, replay_router, write_credentials

from trading.adapters.okx.client import OkxClient
from trading.adapters.okx.recorder import (
    FixtureLeak,
    record_private,
    record_public,
    sanitize,
    write_fixture,
)
from trading.settings import TradingSettings

PRIVATE_NAMES = {
    "account_config",
    "set_leverage",
    "order_place",
    "order_get",
    "order_get_missing",
    "orders_history",
    "orders_pending",
    "algo_pending_with_sl",
    "cancel_algos",
    "close_position",
    "positions_open",
    "positions_empty",
    "balance",
    "positions_history",
    "order_error_below_min",
}


def sources(directory: Path) -> set[str]:
    return {json.loads(p.read_text())[SOURCE_KEY] for p in directory.glob("*.json")}


def is_empty(directory: Path) -> bool:
    return not list(directory.iterdir())


def test_sanitize_removes_account_identifiers_at_any_depth() -> None:
    body = {
        "data": [{"uid": "1", "acctId": "2", "keep": {"mainUid": "3", "x": "y"}}],
        "ip": "9.9.9.9",
    }

    assert sanitize(body) == {"data": [{"keep": {"x": "y"}}]}


def test_write_fixture_marks_the_source_and_sorts_nothing_else(tmp_path: Path) -> None:
    write_fixture(tmp_path, "ticker", {"code": "0", "data": []}, secrets=())

    saved = json.loads((tmp_path / "ticker.json").read_text(encoding="utf-8"))
    assert saved == {SOURCE_KEY: "recorded", "code": "0", "data": []}


SECRETS = ("my-key-value", "my-secret-value", "my-pass-phrase")


@pytest.mark.parametrize("secret", SECRETS)
def test_write_fixture_refuses_a_body_containing_a_secret(tmp_path: Path, secret: str) -> None:
    body: dict[str, Any] = {"code": "0", "data": [{"note": f"echo {secret} here"}]}

    with pytest.raises(FixtureLeak):
        write_fixture(tmp_path, "x", body, secrets=SECRETS)

    assert list(tmp_path.iterdir()) == []


def test_write_fixture_refuses_a_signature_shaped_value(tmp_path: Path) -> None:
    body = {"code": "0", "data": [{"sign": "5KlCItRxE039QKll2OJlbYeUcSiPGR/z10UR7bbl68o="}]}

    with pytest.raises(FixtureLeak):
        write_fixture(tmp_path, "x", body, secrets=())


@respx.mock
async def test_public_recording_writes_ticker_candles_and_instruments_per_symbol(
    tmp_path: Path,
) -> None:
    replay_router(respx.mock)
    client = OkxClient(TradingSettings(), None)

    written = await record_public(client, tmp_path, symbols=("BTC-USDT-SWAP", "ETH-USDT-SWAP"))
    await client.aclose()

    assert written == sorted(
        f"{kind}_{symbol}"
        for kind in ("ticker", "candles", "instruments")
        for symbol in ("BTC-USDT-SWAP", "ETH-USDT-SWAP")
    )
    assert sources(tmp_path) == {"recorded"}


@pytest.fixture
def secret_dir(tmp_path: Path) -> Path:
    directory = tmp_path / "secrets"
    directory.mkdir()
    return directory


@pytest.fixture
def out_dir(tmp_path: Path) -> Path:
    directory = tmp_path / "out"
    directory.mkdir()
    return directory


@respx.mock
async def test_private_recording_follows_the_minimal_trade_and_cleans_up(
    secret_dir: Path, out_dir: Path
) -> None:
    replay = replay_router(respx.mock)
    replay.reject_next_with = "order_error_below_min"
    client = OkxClient(TradingSettings(), write_credentials(secret_dir))

    written = await record_private(client, out_dir, symbol="BTC-USDT-SWAP")
    await client.aclose()

    assert set(written) >= PRIVATE_NAMES
    assert replay.position_open is False  # the recorder closes what it opened


@respx.mock
async def test_private_recording_refuses_when_a_response_echoes_the_passphrase(
    secret_dir: Path, out_dir: Path
) -> None:
    replay_router(respx.mock)
    leak = {"code": "0", "msg": "", "data": [{"posMode": "net_mode", "note": TEST_PASSPHRASE}]}
    respx.get(f"{BASE}/api/v5/account/config").mock(return_value=httpx.Response(200, json=leak))
    client = OkxClient(TradingSettings(), write_credentials(secret_dir))

    with pytest.raises(FixtureLeak):
        await record_private(client, out_dir, symbol="BTC-USDT-SWAP")
    await client.aclose()

    assert is_empty(out_dir)


def test_the_committed_private_fixtures_cover_every_recorder_name() -> None:
    assert set(fixture_names()) >= PRIVATE_NAMES
