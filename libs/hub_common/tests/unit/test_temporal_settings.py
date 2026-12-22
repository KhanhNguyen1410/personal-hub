"""Temporal connection settings and the connect helper."""

import asyncio
from collections.abc import AsyncIterator

import pytest

from hub_common.temporal import TemporalSettings, TemporalUnavailable, connect

SHORT_TIMEOUT_SECONDS = 0.2


def test_settings_read_hub_temporal_prefix(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HUB_TEMPORAL_ADDRESS", "temporal:7233")
    monkeypatch.setenv("HUB_TEMPORAL_NAMESPACE", "other")
    monkeypatch.setenv("HUB_TEMPORAL_CONNECT_TIMEOUT_SECONDS", "2.5")

    settings = TemporalSettings()

    assert (settings.address, settings.namespace, settings.connect_timeout_seconds) == (
        "temporal:7233",
        "other",
        2.5,
    )


def test_settings_default_to_the_hub_namespace(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HUB_TEMPORAL_ADDRESS", "temporal:7233")

    assert TemporalSettings().namespace == "hub"


async def test_connect_fails_fast_when_server_is_missing() -> None:
    # Port 1 refuses the connection at once.
    settings = TemporalSettings(address="127.0.0.1:1")

    with pytest.raises(TemporalUnavailable):
        await connect(settings)


@pytest.fixture
async def silent_server() -> AsyncIterator[str]:
    """A TCP server that accepts and never answers: the client can only time out."""

    async def hold(_reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await asyncio.sleep(SHORT_TIMEOUT_SECONDS * 10)
        writer.close()

    server = await asyncio.start_server(hold, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    yield f"127.0.0.1:{port}"
    server.close()


async def test_connect_times_out_when_server_does_not_answer(silent_server: str) -> None:
    settings = TemporalSettings(
        address=silent_server, connect_timeout_seconds=SHORT_TIMEOUT_SECONDS
    )

    with pytest.raises(TemporalUnavailable):
        await connect(settings)
