"""Tests never reach a real Bybit host; only the `smoke` marker may."""

import socket
from collections.abc import Callable, Iterator
from typing import Any, Final

import pytest
from testcontainers.core.container import DockerContainer

from hub_tools.testing.postgres import PostgresStartError, start_postgres

REAL_HOST_SUFFIX: Final = "bybit.com"


class RealExchangeBlocked(OSError):  # noqa: N818 - an OSError so httpx maps it to ConnectError
    """A test tried to resolve a Bybit host."""


@pytest.fixture(autouse=True)
def block_real_bybit_hosts(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> Iterator[None]:
    # LEARN: respx chặn ở tầng httpx và không bao giờ phát DNS; chặn thêm ở getaddrinfo để một
    # client quên mock cũng không ra mạng thật. Test `smoke` được miễn vì chạy qua Compose.
    if request.node.get_closest_marker("smoke") is not None:
        yield
        return
    real: Callable[..., Any] = socket.getaddrinfo

    def guarded(host: Any, *args: Any, **kwargs: Any) -> Any:
        # WATCH: asyncio/anyio truyền host dạng bytes, không phải str.
        name = host.decode() if isinstance(host, bytes) else str(host)
        if name.lower().endswith(REAL_HOST_SUFFIX):
            msg = f"tests must not call the real exchange: {host}"
            raise RealExchangeBlocked(msg)
        return real(host, *args, **kwargs)

    monkeypatch.setattr(socket, "getaddrinfo", guarded)
    yield


# LEARN: một container Postgres cho cả phiên test; integration và workflow (đầu-cuối) dùng chung.
@pytest.fixture(scope="session")
def postgres() -> Iterator[DockerContainer]:
    try:
        container = start_postgres()
    except PostgresStartError as error:
        pytest.fail(str(error))
    try:
        yield container
    finally:
        container.stop()
