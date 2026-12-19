"""require_scope: 401 and 403 problem responses, and claims reaching the handler."""

from collections.abc import AsyncIterator
from typing import Annotated

import pytest
from fastapi import Depends, FastAPI
from httpx import ASGITransport, AsyncClient

from hub_common.auth import KeysUnavailable, TokenClaims, install_auth, require_scope
from hub_common.testing.tokens import DEFAULT_ISSUER as ISSUER
from hub_common.testing.tokens import TokenFactory
from hub_common.web import RequestIdMiddleware, install_problem_handlers


@pytest.fixture
async def api(factory: TokenFactory) -> AsyncIterator[AsyncClient]:
    app = FastAPI()
    app.add_middleware(RequestIdMiddleware)
    install_problem_handlers(app, {})
    install_auth(app, keys=factory.key_source(), issuer=ISSUER)

    read_claims = Annotated[TokenClaims, Depends(require_scope("hub:read"))]
    write_claims = Annotated[TokenClaims, Depends(require_scope("hub:write"))]

    @app.get("/read")
    async def read(claims: read_claims) -> dict[str, str]:
        return {"sub": claims.subject}

    @app.get("/write")
    async def write(claims: write_claims) -> dict[str, str]:
        return {"sub": claims.subject}

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client


async def test_missing_bearer_is_401_with_www_authenticate(api: AsyncClient) -> None:
    response = await api.get("/read")

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == 'Bearer error="invalid_token"'
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["type"] == "urn:hub:problem:invalid-token"


async def test_forged_token_is_401(api: AsyncClient) -> None:
    response = await api.get("/read", headers={"Authorization": "Bearer not.a.jwt"})

    assert response.status_code == 401


async def test_non_bearer_scheme_is_401(api: AsyncClient, factory: TokenFactory) -> None:
    response = await api.get("/read", headers={"Authorization": f"Basic {factory.issue()}"})

    assert response.status_code == 401


async def test_missing_scope_is_403(api: AsyncClient, factory: TokenFactory) -> None:
    response = await api.get("/write", headers={"Authorization": f"Bearer {factory.issue()}"})

    assert response.status_code == 403
    assert response.json()["type"] == "urn:hub:problem:insufficient-scope"
    assert response.headers["www-authenticate"] == (
        'Bearer error="insufficient_scope", scope="hub:write"'
    )


async def test_matching_scope_passes_claims_to_handler(
    api: AsyncClient, factory: TokenFactory
) -> None:
    token = factory.issue(subject="u-9")

    response = await api.get("/read", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 200
    assert response.json() == {"sub": "u-9"}


async def test_missing_keys_are_503_with_retry_after(factory: TokenFactory) -> None:
    class NoKeys:
        async def get_key(self, kid: str) -> object:  # noqa: ARG002
            raise KeysUnavailable

    app = FastAPI()
    app.add_middleware(RequestIdMiddleware)
    install_problem_handlers(app, {})
    install_auth(app, keys=NoKeys(), issuer=ISSUER)  # type: ignore[arg-type]

    @app.get("/read")
    async def read(claims: Annotated[TokenClaims, Depends(require_scope("hub:read"))]) -> str:
        return claims.subject

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/read", headers={"Authorization": f"Bearer {factory.issue()}"})

    assert response.status_code == 503
    assert response.headers["retry-after"] == "5"
    assert response.json()["type"] == "urn:hub:problem:auth-keys-unavailable"
