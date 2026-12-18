"""The login backoff is keyed by IP, so an unusable address must be refused, never pooled."""

import pytest
from starlette.requests import Request

from core.adapters.http.auth import client_ip
from core.domain.errors import ClientAddressUnknown


def request_from(client: tuple[str, int] | None) -> Request:
    return Request({"type": "http", "client": client, "headers": []})


def test_returns_the_peer_address() -> None:
    assert client_ip(request_from(("203.0.113.9", 4000))) == "203.0.113.9"


@pytest.mark.parametrize("client", [None, ("not-an-ip", 4000)])
def test_refuses_a_request_without_a_usable_address(client: tuple[str, int] | None) -> None:
    with pytest.raises(ClientAddressUnknown):
        client_ip(request_from(client))
