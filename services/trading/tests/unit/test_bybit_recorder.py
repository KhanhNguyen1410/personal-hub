"""`record-fixtures`: what it writes, what it strips and when it refuses to write."""

import json
from pathlib import Path
from typing import Any

import pytest
import respx
from bybit_fixtures import SOURCE_KEY, fixture_names
from bybit_replay import replay_router
from bybit_stub import TEST_SECRET, write_credentials

from trading.adapters.bybit.client import BybitClient
from trading.adapters.bybit.recorder import (
    AccountNotFlat,
    FixtureLeak,
    record_private,
    record_public,
    sanitize,
    write_all,
)
from trading.settings import TradingSettings

SYMBOLS = ("BTCUSDT", "ETHUSDT")
PUBLIC_NAMES = {f"{kind}_{s}" for kind in ("tickers", "kline", "instruments") for s in SYMBOLS}
PRIVATE_NAMES = {
    "position_flat",
    "set_leverage",
    "set_leverage_unchanged",
    "wallet_balance",
    "order_error_below_min",
    "order_place",
    "order_realtime",
    "order_realtime_missing",
    "order_history_missing",
    "order_history",
    "positions_open",
    "open_orders_tpsl",
    "cancel_all",
    "open_orders_empty",
    "close_place",
    "close_realtime",
    "positions_empty",
    "closed_pnl",
    "order_error_reduce_only_flat",
}


def is_empty(directory: Path) -> bool:
    return not list(directory.iterdir())


@pytest.fixture
def out_dir(tmp_path: Path) -> Path:
    directory = tmp_path / "out"
    directory.mkdir()
    return directory


def test_sanitize_removes_account_identifiers_at_any_depth() -> None:
    body = {"result": {"list": [{"userId": 1, "keep": {"uid": "3", "x": "y"}}]}, "ip": "9.9.9.9"}

    assert sanitize(body) == {"result": {"list": [{"keep": {"x": "y"}}]}}


def test_recording_marks_the_source(tmp_path: Path) -> None:
    write_all(tmp_path, {"ticker": {"retCode": 0}}, secrets=())

    saved = json.loads((tmp_path / "ticker.json").read_text(encoding="utf-8"))
    assert saved == {SOURCE_KEY: "recorded", "retCode": 0}


SECRETS = ("my-key-value", "my-secret-value")


@pytest.mark.parametrize("secret", SECRETS)
def test_recording_refuses_a_body_containing_a_secret(tmp_path: Path, secret: str) -> None:
    # "note" is a key `sanitize` drops: the check must look at the raw body, before that.
    body: dict[str, Any] = {"retCode": 0, "result": {"note": f"echo {secret} here"}}

    with pytest.raises(FixtureLeak):
        write_all(tmp_path, {"x": body}, secrets=SECRETS)

    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("value", ["a1" * 32, "X-BAPI-SIGN", "apiKey"])
def test_recording_refuses_signature_shaped_or_header_text(tmp_path: Path, value: str) -> None:
    with pytest.raises(FixtureLeak):
        write_all(tmp_path, {"x": {"retCode": 0, "result": {"v": value}}}, secrets=())


@respx.mock
async def test_public_recording_writes_market_data_per_symbol(out_dir: Path) -> None:
    replay_router(respx.mock)
    client = BybitClient(TradingSettings(), None)

    written = await record_public(client, out_dir, symbols=SYMBOLS)
    await client.aclose()

    assert set(written) == PUBLIC_NAMES


@respx.mock
async def test_private_recording_walks_one_trade_and_leaves_nothing_open(
    tmp_path: Path, out_dir: Path
) -> None:
    replay = replay_router(respx.mock)
    client = BybitClient(TradingSettings(), write_credentials(tmp_path))

    written = await record_private(client, out_dir, symbol="BTCUSDT")
    await client.aclose()

    assert set(written) == PRIVATE_NAMES
    assert replay.position_open is False


@respx.mock
async def test_private_recording_refuses_when_a_response_echoes_the_secret(
    tmp_path: Path, out_dir: Path
) -> None:
    replay = replay_router(respx.mock)
    replay.echo = TEST_SECRET
    client = BybitClient(TradingSettings(), write_credentials(tmp_path))

    with pytest.raises(FixtureLeak):
        await record_private(client, out_dir, symbol="BTCUSDT")
    await client.aclose()

    assert is_empty(out_dir)


@respx.mock
@pytest.mark.parametrize("left", ["position", "order"])
async def test_private_recording_refuses_an_account_that_is_not_flat(
    tmp_path: Path, out_dir: Path, left: str
) -> None:
    replay = replay_router(respx.mock)
    replay.position_open = replay.stops_set = left == "position"
    replay.resting = left == "order"
    client = BybitClient(TradingSettings(), write_credentials(tmp_path))

    with pytest.raises(AccountNotFlat):
        await record_private(client, out_dir, symbol="BTCUSDT")
    await client.aclose()

    sent = [c.request for c in respx.calls if c.request.method == "POST"]
    assert sent == []  # nothing placed, cancelled or closed, not even by the cleanup
    assert is_empty(out_dir)


def test_the_committed_fixtures_cover_the_public_recording() -> None:
    assert set(fixture_names()) >= PUBLIC_NAMES
