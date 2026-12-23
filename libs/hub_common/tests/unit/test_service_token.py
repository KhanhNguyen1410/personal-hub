"""`ServiceTokenProvider` and `ServiceTokenAuth` against a fake `core` (httpx.MockTransport)."""

import asyncio
import traceback
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qsl

import httpx
import pytest
from pydantic import ValidationError

from hub_common.auth import (
    ServiceClientSettings,
    ServiceTokenAuth,
    ServiceTokenProvider,
    ServiceTokenRejected,
    ServiceTokenUnavailable,
)

TOKEN_URL = "http://core:8000/v1/auth/token"
API_URL = "http://bot:8000/v1/messages"
SECRET = "client-secret-value"
TTL_SECONDS = 900
START = datetime(2026, 12, 22, 7, 0, tzinfo=UTC)


@dataclass
class FakeCore:
    """Hands out `t1`, `t2`, ...; the API accepts only tokens listed in `valid`."""

    token_status: int = 200
    token_body: object = None
    valid: set[str] = field(default_factory=set)
    accept_new_tokens: bool = True
    token_requests: list[dict[str, str]] = field(default_factory=list)
    api_requests: list[str] = field(default_factory=list)
    now: datetime = START
    # When set, the first API request waits for it: a response that arrives late.
    gate: asyncio.Event | None = None
    first_api_request: asyncio.Event = field(default_factory=asyncio.Event)

    def clock(self) -> datetime:
        return self.now

    async def handle(self, request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(0)  # let concurrent callers interleave
        if str(request.url) == TOKEN_URL:
            return self._token(request)
        self.api_requests.append(request.headers.get("Authorization", ""))
        self.first_api_request.set()
        if self.gate is not None and len(self.api_requests) == 1:
            await self.gate.wait()
        token = request.headers.get("Authorization", "").removeprefix("Bearer ")
        return httpx.Response(200 if token in self.valid else 401)

    def _token(self, request: httpx.Request) -> httpx.Response:
        self.token_requests.append(dict(parse_qsl(request.content.decode())))
        if self.token_status != 200:
            return httpx.Response(self.token_status, json={"error": "invalid_client"})
        token = f"t{len(self.token_requests)}"
        if self.accept_new_tokens:
            self.valid.add(token)
        body = self.token_body or {
            "access_token": token,
            "token_type": "Bearer",
            "expires_in": TTL_SECONDS,
            "scope": "notify:send",
        }
        return httpx.Response(200, json=body)


@pytest.fixture
def fake_core() -> FakeCore:
    return FakeCore()


@pytest.fixture
async def http(fake_core: FakeCore) -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(transport=httpx.MockTransport(fake_core.handle)) as client:
        yield client


def settings(**overrides: object) -> ServiceClientSettings:
    values: dict[str, object] = {
        "token_url": TOKEN_URL,
        "client_id": "learning-worker",
        "client_secret": SECRET,
        "scopes": ("notify:send", "approval:create"),
        **overrides,
    }
    return ServiceClientSettings.model_validate(values)


def provider(http: httpx.AsyncClient, fake_core: FakeCore) -> ServiceTokenProvider:
    return ServiceTokenProvider(http, settings(), clock=fake_core.clock)


async def test_token_request_is_client_secret_post_with_scopes(
    http: httpx.AsyncClient, fake_core: FakeCore
) -> None:
    await provider(http, fake_core).token()

    assert fake_core.token_requests == [
        {
            "grant_type": "client_credentials",
            "client_id": "learning-worker",
            "client_secret": SECRET,
            "scope": "notify:send approval:create",
        }
    ]


async def test_provider_caches_token_until_refresh_margin(
    http: httpx.AsyncClient, fake_core: FakeCore
) -> None:
    tokens = provider(http, fake_core)
    first = await tokens.token()

    fake_core.now = START + timedelta(seconds=700)  # 200 s left: more than 20% of 900
    still = await tokens.token()
    fake_core.now = START + timedelta(seconds=721)  # 179 s left: refresh
    renewed = await tokens.token()

    assert (first, still, renewed) == ("t1", "t1", "t2")
    assert len(fake_core.token_requests) == 2


async def test_concurrent_callers_trigger_one_token_request(
    http: httpx.AsyncClient, fake_core: FakeCore
) -> None:
    tokens = provider(http, fake_core)

    results = await asyncio.gather(*(tokens.token() for _ in range(50)))

    assert set(results) == {"t1"}
    assert len(fake_core.token_requests) == 1


async def test_invalidate_forces_a_new_token(http: httpx.AsyncClient, fake_core: FakeCore) -> None:
    tokens = provider(http, fake_core)
    await tokens.token()

    tokens.invalidate()

    assert await tokens.token() == "t2"


async def test_invalidating_an_old_token_keeps_the_newer_one(
    http: httpx.AsyncClient, fake_core: FakeCore
) -> None:
    tokens = provider(http, fake_core)
    await tokens.token()
    tokens.invalidate()
    await tokens.token()

    tokens.invalidate("t1")  # a late caller that saw t1 rejected

    assert await tokens.token() == "t2"


async def test_auth_retries_once_after_401_with_new_token(
    http: httpx.AsyncClient, fake_core: FakeCore
) -> None:
    tokens = provider(http, fake_core)
    await tokens.token()
    fake_core.valid.clear()  # core restarted with a new key: t1 is now refused

    response = await http.get(API_URL, auth=ServiceTokenAuth(tokens))

    assert response.status_code == 200
    assert fake_core.api_requests == ["Bearer t1", "Bearer t2"]


async def test_auth_gives_up_after_second_401(http: httpx.AsyncClient, fake_core: FakeCore) -> None:
    fake_core.accept_new_tokens = False

    response = await http.get(API_URL, auth=ServiceTokenAuth(provider(http, fake_core)))

    assert response.status_code == 401
    assert len(fake_core.api_requests) == 2
    assert len(fake_core.token_requests) == 2


async def test_late_401_with_old_token_does_not_drop_the_new_one(
    http: httpx.AsyncClient, fake_core: FakeCore
) -> None:
    tokens = provider(http, fake_core)
    await tokens.token()
    fake_core.valid.clear()
    fake_core.gate = asyncio.Event()
    auth = ServiceTokenAuth(tokens)
    slow = asyncio.create_task(http.get(API_URL, auth=auth))  # sent with t1, answered last
    await fake_core.first_api_request.wait()

    fast = await http.get(API_URL, auth=auth)  # 401 with t1, fetches t2, succeeds
    fake_core.gate.set()
    late = await slow

    assert (fast.status_code, late.status_code) == (200, 200)
    assert len(fake_core.token_requests) == 2


async def test_auth_resends_the_request_body(http: httpx.AsyncClient, fake_core: FakeCore) -> None:
    tokens = provider(http, fake_core)
    await tokens.token()
    fake_core.valid.clear()

    response = await http.post(API_URL, json={"text": "hi"}, auth=ServiceTokenAuth(tokens))

    assert response.status_code == 200
    assert response.request.content == b'{"text":"hi"}'


@pytest.mark.parametrize("status", [400, 401])
async def test_rejected_credentials_raise_without_retry(
    http: httpx.AsyncClient, fake_core: FakeCore, status: int
) -> None:
    fake_core.token_status = status

    with pytest.raises(ServiceTokenRejected) as err:
        await provider(http, fake_core).token()

    assert len(fake_core.token_requests) == 1
    assert SECRET not in str(err.value)


@pytest.mark.parametrize("status", [500, 503])
async def test_server_error_is_unavailable(
    http: httpx.AsyncClient, fake_core: FakeCore, status: int
) -> None:
    fake_core.token_status = status

    with pytest.raises(ServiceTokenUnavailable):
        await provider(http, fake_core).token()


async def test_malformed_token_response_is_unavailable(
    http: httpx.AsyncClient, fake_core: FakeCore
) -> None:
    fake_core.token_body = {"access_token": "x"}  # no expires_in

    with pytest.raises(ServiceTokenUnavailable):
        await provider(http, fake_core).token()


async def test_network_error_is_unavailable() -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(refuse)) as client:
        with pytest.raises(ServiceTokenUnavailable):
            await ServiceTokenProvider(client, settings()).token()


async def test_provider_works_on_a_client_whose_default_auth_is_itself(
    fake_core: FakeCore,
) -> None:
    async with httpx.AsyncClient(transport=httpx.MockTransport(fake_core.handle)) as client:
        tokens = ServiceTokenProvider(client, settings(), clock=fake_core.clock)
        client.auth = ServiceTokenAuth(tokens)

        response = await client.get(API_URL)

    assert response.status_code == 200
    assert fake_core.token_requests[0]["client_id"] == "learning-worker"


def test_sync_client_is_refused() -> None:
    auth = ServiceTokenAuth(ServiceTokenProvider(httpx.AsyncClient(), settings()))
    transport = httpx.MockTransport(lambda _: httpx.Response(200))

    with httpx.Client(transport=transport) as client, pytest.raises(TypeError, match="Async"):
        client.get(API_URL, auth=auth)


def test_secret_is_hidden_in_settings_repr() -> None:
    assert SECRET not in repr(settings())


@pytest.mark.parametrize("margin", [0, 1, -0.1])
def test_refresh_margin_must_be_a_fraction(margin: float) -> None:
    with pytest.raises(ValueError, match="refresh_margin"):
        settings(refresh_margin=margin)


def test_empty_client_secret_is_refused() -> None:
    with pytest.raises(ValidationError, match="client_secret"):
        ServiceClientSettings.model_validate(
            {"token_url": "http://core/v1/auth/token", "client_id": "x", "client_secret": ""}
        )


def test_invalid_settings_never_print_the_value() -> None:
    with pytest.raises(ValidationError) as caught:
        ServiceClientSettings.model_validate({"client_secret": "s3cret-value"})

    assert "s3cret-value" not in str(caught.value)


async def test_a_malformed_token_body_is_not_quoted_in_the_traceback(
    http: httpx.AsyncClient, fake_core: FakeCore
) -> None:
    fake_core.token_body = {"access_token": "leaked-token-value", "expires_in": "soon"}

    with pytest.raises(ServiceTokenUnavailable) as caught:
        await provider(http, fake_core).token()

    assert "soon" not in "".join(traceback.format_exception(caught.value))
