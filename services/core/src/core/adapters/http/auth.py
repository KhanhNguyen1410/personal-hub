"""`/v1/auth/*`: thin; it parses input, calls a use case, shapes the output."""

import ipaddress
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Final, cast

import structlog
from fastapi import APIRouter, Depends, FastAPI, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from core.adapters.http.csrf import require_allowed_origin
from core.application.login import Login, LoginResult
from core.application.refresh import Logout, LogoutAll, RefreshSession
from core.domain.errors import (
    ClientAddressUnknown,
    InvalidCredentials,
    InvalidMfaCode,
    LoginBlocked,
    MfaEnrollmentRequired,
    MfaNotEnrolled,
    MfaRequired,
    MfaSetupExpired,
    MfaUnavailable,
    OriginNotAllowed,
    ReauthenticationFailed,
    RefreshRejected,
    RefreshReused,
    SetupCodeRejected,
)
from hub_common.auth import InvalidToken, TokenClaims, current_claims
from hub_common.web import ProblemSpec
from hub_common.web.problems import problem_response

REFRESH_COOKIE = "hub_refresh"
# Only the auth endpoints receive the cookie, so the refresh token never rides with API calls.
REFRESH_COOKIE_PATH = "/api/core/v1/auth"
NO_STORE = "no-store"
MAX_USERNAME_LENGTH = 128
MAX_PASSWORD_LENGTH = 1024
MAX_CODE_LENGTH = 64

log = structlog.get_logger()


class LoginRequest(BaseModel):
    # LEARN: giới hạn độ dài để argon2 không bị bắt hash một chuỗi vài MB (DoS bằng CPU).
    username: str = Field(min_length=1, max_length=MAX_USERNAME_LENGTH)
    password: str = Field(min_length=1, max_length=MAX_PASSWORD_LENGTH)
    # One-time code or recovery code; left out until the server answers `mfa-required`.
    code: str | None = Field(default=None, max_length=MAX_CODE_LENGTH)


class AccessTokenResponse(BaseModel):
    access_token: str
    token_type: str = "Bearer"
    expires_in: int


def refresh_cookie(value: str, *, max_age: int) -> str:
    """A `Set-Cookie` value for the refresh token; `max_age=0` clears it.

    WATCH: tự ghép chuỗi vì `Response.set_cookie` của Starlette ghi `SameSite=strict` (chữ thường).
    """
    return (
        f"{REFRESH_COOKIE}={value}; HttpOnly; Max-Age={max_age}; "
        f"Path={REFRESH_COOKIE_PATH}; SameSite=Strict; Secure"
    )


@dataclass(frozen=True, slots=True, kw_only=True)
class CookiePolicy:
    public_origin: str
    max_age: int


INVALID_REFRESH = ProblemSpec(
    status=401, slug="invalid-refresh-token", title="Invalid refresh token"
)
ORIGIN_NOT_ALLOWED = ProblemSpec(status=403, slug="origin-not-allowed", title="Origin not allowed")
INVALID_REFRESH_DETAIL = "Invalid refresh token"

CLIENT_ADDRESS_UNKNOWN = ProblemSpec(
    status=400, slug="client-address-unknown", title="Client address unknown"
)
LOGIN_BACKOFF = ProblemSpec(status=429, slug="login-backoff", title="Too many attempts")
INVALID_CREDENTIALS = ProblemSpec(
    status=401, slug="invalid-credentials", title="Invalid credentials"
)
# Every one of these is raised only after the password was right, or for a logged-in user.
MFA_PROBLEMS: Final[Mapping[type[Exception], ProblemSpec]] = {
    MfaRequired: ProblemSpec(status=401, slug="mfa-required", title="Second factor required"),
    InvalidMfaCode: ProblemSpec(status=401, slug="invalid-mfa-code", title="Invalid code"),
    MfaEnrollmentRequired: ProblemSpec(
        status=403, slug="mfa-enrollment-required", title="Second factor not set up"
    ),
    ReauthenticationFailed: ProblemSpec(
        status=403, slug="reauthentication-failed", title="Reauthentication failed"
    ),
    MfaNotEnrolled: ProblemSpec(
        status=409, slug="mfa-not-enrolled", title="Second factor not set up"
    ),
    MfaSetupExpired: ProblemSpec(status=409, slug="mfa-setup-expired", title="Setup expired"),
    SetupCodeRejected: ProblemSpec(
        status=422, slug="setup-code-rejected", title="Setup code rejected"
    ),
}
MFA_UNAVAILABLE = ProblemSpec(status=503, slug="mfa-unavailable", title="Second factor unavailable")


def install_auth_problems(app: FastAPI) -> None:
    async def handle_invalid_credentials(request: Request, exc: Exception) -> JSONResponse:
        response = problem_response(request, spec=INVALID_CREDENTIALS, detail=str(exc))
        # WATCH: lỗi đăng nhập cũng không được cache, như thành công.
        response.headers["Cache-Control"] = NO_STORE
        return response

    async def handle_invalid_refresh(request: Request, _: Exception) -> JSONResponse:
        # WATCH: cùng một body cho "sai" và "dùng lại", để kẻ trộm không biết mình bị phát hiện.
        response = problem_response(request, spec=INVALID_REFRESH, detail=INVALID_REFRESH_DETAIL)
        response.headers["Cache-Control"] = NO_STORE
        response.headers.append("Set-Cookie", refresh_cookie("", max_age=0))
        return response

    async def handle_origin(request: Request, exc: Exception) -> JSONResponse:
        return problem_response(request, spec=ORIGIN_NOT_ALLOWED, detail=str(exc))

    async def handle_blocked(request: Request, exc: Exception) -> JSONResponse:
        # Starlette types handlers with `Exception`; this one is registered only for LoginBlocked.
        blocked = cast(LoginBlocked, exc)
        response = problem_response(request, spec=LOGIN_BACKOFF, detail=str(exc))
        response.headers["Retry-After"] = str(blocked.retry_after)
        response.headers["Cache-Control"] = NO_STORE
        return response

    async def handle_unknown_address(request: Request, exc: Exception) -> JSONResponse:
        return problem_response(request, spec=CLIENT_ADDRESS_UNKNOWN, detail=str(exc))

    async def handle_mfa_unavailable(request: Request, exc: Exception) -> JSONResponse:
        # Nobody can log in until an operator acts, so this one must reach the alerts.
        log.error("mfa_unavailable", reason="HUB_CORE_MFA_KEY is missing or not the right key")
        return _no_store(problem_response(request, spec=MFA_UNAVAILABLE, detail=str(exc)))

    def mfa_handler(spec: ProblemSpec) -> Any:
        async def handle(request: Request, exc: Exception) -> JSONResponse:
            return _no_store(problem_response(request, spec=spec, detail=str(exc)))

        return handle

    for exception_type, spec in MFA_PROBLEMS.items():
        app.add_exception_handler(exception_type, mfa_handler(spec))
    app.add_exception_handler(MfaUnavailable, handle_mfa_unavailable)
    app.add_exception_handler(ClientAddressUnknown, handle_unknown_address)
    app.add_exception_handler(LoginBlocked, handle_blocked)
    app.add_exception_handler(InvalidCredentials, handle_invalid_credentials)
    app.add_exception_handler(RefreshRejected, handle_invalid_refresh)
    app.add_exception_handler(RefreshReused, handle_invalid_refresh)
    app.add_exception_handler(OriginNotAllowed, handle_origin)


def _no_store(response: JSONResponse) -> JSONResponse:
    response.headers["Cache-Control"] = NO_STORE
    return response


def build_auth_router(  # noqa: PLR0913 - one use case per endpoint, wired by bootstrap
    *,
    login: Login,
    refresh: RefreshSession,
    logout: Logout,
    logout_all: LogoutAll,
    cookies: CookiePolicy,
) -> APIRouter:
    guard = [Depends(require_allowed_origin(cookies.public_origin))]
    router = APIRouter(prefix="/v1/auth", tags=["auth"])

    def respond(result: LoginResult, response: Response) -> AccessTokenResponse:
        response.headers["Cache-Control"] = NO_STORE
        response.headers.append(
            "Set-Cookie", refresh_cookie(result.refresh_token, max_age=cookies.max_age)
        )
        return AccessTokenResponse(
            access_token=result.access.token, expires_in=result.access.expires_in
        )

    @router.post("/login", dependencies=guard)
    async def login_endpoint(
        body: LoginRequest, request: Request, response: Response
    ) -> AccessTokenResponse:
        result = await login(body.username, body.password, ip=client_ip(request), code=body.code)
        return respond(result, response)

    @router.post("/refresh", dependencies=guard)
    async def refresh_endpoint(request: Request, response: Response) -> AccessTokenResponse:
        token = request.cookies.get(REFRESH_COOKIE)
        if not token:
            raise RefreshRejected
        return respond(await refresh(token, ip=client_ip(request)), response)

    @router.post("/logout", status_code=204, dependencies=guard)
    async def logout_endpoint(request: Request) -> Response:
        await logout(request.cookies.get(REFRESH_COOKIE))
        return cleared_response()

    @router.post("/logout-all", status_code=204)
    async def logout_all_endpoint(claims: TokenClaims = Depends(current_claims)) -> Response:  # noqa: B008
        await logout_all(subject_id(claims))
        return cleared_response()

    return router


def subject_id(claims: TokenClaims) -> uuid.UUID:
    """The user behind the token; a service token (`client:<id>`) is not a user."""
    try:
        return uuid.UUID(claims.subject)
    except ValueError as err:
        raise InvalidToken() from err


def client_ip(request: Request) -> str:
    # WATCH: không gộp địa chỉ lạ vào một bucket chung, vì khi đó một kẻ tấn công chặn được mọi
    # người trong bucket. Qua Traefik địa chỉ luôn hợp lệ, nên thiếu nghĩa là cấu hình sai.
    host = request.client.host if request.client else ""
    try:
        return str(ipaddress.ip_address(host))
    except ValueError as err:
        raise ClientAddressUnknown from err


def cleared_response() -> Response:
    response = Response(status_code=204, headers={"Cache-Control": NO_STORE})
    response.headers.append("Set-Cookie", refresh_cookie("", max_age=0))
    return response
