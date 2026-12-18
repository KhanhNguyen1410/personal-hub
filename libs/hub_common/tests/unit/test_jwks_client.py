"""JWKSClient: cache, rate-limited refresh and stale-if-error."""

import asyncio
from collections.abc import AsyncIterator, Iterator

import httpx
import jwt
import pytest
import respx
from cryptography.hazmat.primitives.asymmetric import ec
from jwt.algorithms import ECAlgorithm
from structlog.testing import capture_logs

from hub_common.auth import InvalidToken, JWKSClient
from hub_common.testing.tokens import TokenFactory

URL = "https://core.test/.well-known/jwks.json"
TTL = 300.0
MIN_REFRESH = 30.0


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def router() -> Iterator[respx.MockRouter]:
    with respx.mock(assert_all_called=False) as mock:
        yield mock


@pytest.fixture
async def http() -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient() as client:
        yield client


@pytest.fixture
def jwks(router: respx.MockRouter, factory: TokenFactory) -> respx.Route:
    return router.get(URL).respond(json=factory.jwks())


@pytest.fixture
def client(http: httpx.AsyncClient, clock: FakeClock) -> JWKSClient:
    return JWKSClient(
        http, URL, ttl_seconds=TTL, min_refresh_interval_seconds=MIN_REFRESH, clock=clock
    )


async def test_loads_keys_once_and_serves_the_cache(
    client: JWKSClient, jwks: respx.Route, factory: TokenFactory
) -> None:
    for _ in range(3):
        key = await client.get_key(factory.current_kid)
        assert key.key_id == factory.current_kid

    assert jwks.call_count == 1


async def test_unknown_kid_triggers_one_refresh(
    client: JWKSClient, jwks: respx.Route, factory: TokenFactory, clock: FakeClock
) -> None:
    await client.get_key(factory.current_kid)
    factory.rotate()
    jwks.respond(json=factory.jwks())
    clock.advance(MIN_REFRESH + 1)

    key = await client.get_key(factory.current_kid)

    assert key.key_id == factory.current_kid
    assert jwks.call_count == 2


async def test_unknown_kid_refresh_is_rate_limited(client: JWKSClient, jwks: respx.Route) -> None:
    for number in range(20):
        with pytest.raises(InvalidToken):
            await client.get_key(f"forged-{number}")

    assert jwks.call_count == 1


async def test_keeps_stale_keys_when_jwks_endpoint_is_down(
    client: JWKSClient, jwks: respx.Route, factory: TokenFactory, clock: FakeClock
) -> None:
    await client.get_key(factory.current_kid)
    jwks.respond(503)
    clock.advance(TTL + 1)

    with capture_logs() as logs:
        key = await client.get_key(factory.current_kid)

    assert key.key_id == factory.current_kid
    assert "jwks_refresh_failed" in [entry["event"] for entry in logs]


async def test_fails_when_endpoint_is_down_and_nothing_is_cached(
    client: JWKSClient, jwks: respx.Route, factory: TokenFactory
) -> None:
    jwks.respond(503)

    with pytest.raises(InvalidToken):
        await client.get_key(factory.current_kid)


async def test_concurrent_refreshes_share_one_request(
    client: JWKSClient, jwks: respx.Route, factory: TokenFactory
) -> None:
    keys = await asyncio.gather(*(client.get_key(factory.current_kid) for _ in range(10)))

    assert len(keys) == 10
    assert jwks.call_count == 1


async def test_ignores_non_rsa_keys(
    client: JWKSClient, jwks: respx.Route, factory: TokenFactory
) -> None:
    ec_public = ec.generate_private_key(ec.SECP256R1()).public_key()
    ec_jwk = {**ECAlgorithm.to_jwk(ec_public, as_dict=True), "kid": "ec-1"}
    jwks.respond(json={"keys": [ec_jwk, *factory.jwks()["keys"]]})

    with pytest.raises(InvalidToken):
        await client.get_key("ec-1")
    assert isinstance(await client.get_key(factory.current_kid), jwt.PyJWK)


@pytest.fixture
async def warm(
    client: JWKSClient, jwks: respx.Route, factory: TokenFactory
) -> tuple[JWKSClient, str]:
    assert jwks.call_count == 0  # the route is mocked but nothing was fetched yet
    await client.get_key(factory.current_kid)
    return client, factory.current_kid


@pytest.mark.parametrize("body", [{"keys": []}, {"keys": [{"kty": "oct"}]}, []])
async def test_keeps_known_keys_when_jwks_comes_back_without_usable_keys(
    warm: tuple[JWKSClient, str], jwks: respx.Route, clock: FakeClock, body: object
) -> None:
    client, kid = warm
    jwks.respond(json=body)
    clock.advance(TTL + 1)

    assert await client.get_key(kid) is not None
