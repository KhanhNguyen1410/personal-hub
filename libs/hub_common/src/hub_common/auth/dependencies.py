"""FastAPI glue: install once per app, then `Depends(require_scope("..."))`."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse

from hub_common.auth.claims import TokenClaims
from hub_common.auth.errors import InsufficientScope, InvalidToken, KeysUnavailable
from hub_common.auth.keys import KeySource
from hub_common.auth.verify import verify_token
from hub_common.metrics import AUTH_REJECTIONS, INSUFFICIENT_SCOPE, INVALID_TOKEN
from hub_common.web.problems import ProblemSpec, problem_response

BEARER_PREFIX = "bearer"
UNAUTHORIZED = ProblemSpec(status=401, slug="invalid-token", title="Invalid token")
FORBIDDEN = ProblemSpec(status=403, slug="insufficient-scope", title="Insufficient scope")
KEYS_UNAVAILABLE = ProblemSpec(
    status=503, slug="auth-keys-unavailable", title="Signing keys unavailable"
)
KEYS_RETRY_AFTER_SECONDS = 5


@dataclass(frozen=True, slots=True, kw_only=True)
class AuthState:
    keys: KeySource
    issuer: str


def install_auth(app: FastAPI, *, keys: KeySource, issuer: str) -> None:
    """Keep the auth state on the app and map auth errors to problem+json."""
    app.state.auth = AuthState(keys=keys, issuer=issuer)

    async def handle_invalid(request: Request, exc: Exception) -> JSONResponse:
        AUTH_REJECTIONS.labels(reason=INVALID_TOKEN).inc()
        response = problem_response(request, spec=UNAUTHORIZED, detail=str(exc))
        response.headers["WWW-Authenticate"] = 'Bearer error="invalid_token"'
        return response

    async def handle_scope(request: Request, exc: Exception) -> JSONResponse:
        assert isinstance(exc, InsufficientScope)  # narrows the type for mypy
        AUTH_REJECTIONS.labels(reason=INSUFFICIENT_SCOPE).inc()
        response = problem_response(request, spec=FORBIDDEN, detail=str(exc))
        response.headers["WWW-Authenticate"] = (
            f'Bearer error="insufficient_scope", scope="{exc.required}"'
        )
        return response

    async def handle_keys(request: Request, exc: Exception) -> JSONResponse:
        response = problem_response(request, spec=KEYS_UNAVAILABLE, detail=str(exc))
        response.headers["Retry-After"] = str(KEYS_RETRY_AFTER_SECONDS)
        return response

    app.add_exception_handler(KeysUnavailable, handle_keys)
    app.add_exception_handler(InvalidToken, handle_invalid)
    app.add_exception_handler(InsufficientScope, handle_scope)


async def current_claims(request: Request) -> TokenClaims:
    """Dependency: the verified claims of the bearer token, no scope required."""
    state: AuthState = request.app.state.auth
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    if scheme.lower() != BEARER_PREFIX or not token.strip():
        raise InvalidToken()
    return await verify_token(token.strip(), keys=state.keys, issuer=state.issuer)


def require_scope(scope: str) -> Callable[..., Awaitable[TokenClaims]]:
    """Dependency factory.

    # JAVA≈: @PreAuthorize("hasAuthority('SCOPE_x')")
    """

    async def dependency(claims: TokenClaims = Depends(current_claims)) -> TokenClaims:  # noqa: B008
        if scope not in claims.scopes:
            raise InsufficientScope(scope)
        return claims

    return dependency
