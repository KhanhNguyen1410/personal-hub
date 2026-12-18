"""`/v1/auth/*`: thin; it parses input, calls a use case, shapes the output."""

from fastapi import APIRouter, FastAPI, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from core.application.login import Login, LoginResult
from core.domain.errors import InvalidCredentials
from hub_common.web import ProblemSpec
from hub_common.web.problems import problem_response

REFRESH_COOKIE = "hub_refresh"
# Only the auth endpoints receive the cookie, so the refresh token never rides with API calls.
REFRESH_COOKIE_PATH = "/api/core/v1/auth"
NO_STORE = "no-store"
MAX_USERNAME_LENGTH = 128
MAX_PASSWORD_LENGTH = 1024


class LoginRequest(BaseModel):
    # LEARN: giới hạn độ dài để argon2 không bị bắt hash một chuỗi vài MB (DoS bằng CPU).
    username: str = Field(min_length=1, max_length=MAX_USERNAME_LENGTH)
    password: str = Field(min_length=1, max_length=MAX_PASSWORD_LENGTH)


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


INVALID_CREDENTIALS = ProblemSpec(
    status=401, slug="invalid-credentials", title="Invalid credentials"
)


def install_auth_problems(app: FastAPI) -> None:
    async def handle_invalid_credentials(request: Request, exc: Exception) -> JSONResponse:
        response = problem_response(request, spec=INVALID_CREDENTIALS, detail=str(exc))
        # WATCH: lỗi đăng nhập cũng không được cache, như thành công.
        response.headers["Cache-Control"] = NO_STORE
        return response

    app.add_exception_handler(InvalidCredentials, handle_invalid_credentials)


def build_auth_router(*, login: Login, refresh_ttl_seconds: int) -> APIRouter:
    router = APIRouter(prefix="/v1/auth", tags=["auth"])

    @router.post("/login")
    async def login_endpoint(
        body: LoginRequest, request: Request, response: Response
    ) -> AccessTokenResponse:
        ip = request.client.host if request.client else ""
        result: LoginResult = await login(body.username, body.password, ip=ip)
        response.headers["Cache-Control"] = NO_STORE
        response.headers.append(
            "Set-Cookie", refresh_cookie(result.refresh_token, max_age=refresh_ttl_seconds)
        )
        return AccessTokenResponse(
            access_token=result.access.token, expires_in=result.access.expires_in
        )

    return router
