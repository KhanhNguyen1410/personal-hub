"""Service tokens: a service logs in to `core` with its own client id and secret (§3.4).

# JAVA≈: `OAuth2AuthorizedClientManager` của Spring Security với grant `client_credentials`,
# cộng một `ExchangeFilterFunction` gắn Bearer vào mỗi request.
"""

import asyncio
from collections.abc import AsyncGenerator, Callable, Generator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated, NoReturn

import httpx
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    PositiveFloat,
    PositiveInt,
    SecretStr,
    ValidationError,
)
from pydantic_settings import BaseSettings, SettingsConfigDict

from hub_common.auth.errors import ServiceTokenRejected, ServiceTokenUnavailable

GRANT_TYPE = "client_credentials"
UNAUTHORIZED = 401
SERVER_ERROR = 500
TOO_MANY_REQUESTS = 429
CLIENT_ERROR = 400
# The base `httpx.Auth` sends the request unchanged: an explicit "no auth" for the token request.
NO_AUTH = httpx.Auth()


def utc_now() -> datetime:
    return datetime.now(UTC)


class ServiceClientSettings(BaseSettings):
    """How one service logs in to `core`. Read from `HUB_SERVICE_CLIENT_*`.

    Attributes:
        token_url: `core`'s token endpoint, inside the Compose network.
        client_id: This service's client id, e.g. `learning-worker`.
        client_secret: The secret `make seed-service-clients` registered.
        scopes: Scopes to ask for; empty asks for every scope the client is allowed.
        timeout_seconds: Timeout of one token request.
        refresh_margin: Fetch a new token when less than this fraction of its lifetime is left.
    """

    # WATCH: pydantic in `input_value=` (gồm cả bí mật đã đọc được) khi thiếu hoặc sai một biến.
    model_config = SettingsConfigDict(
        env_prefix="HUB_SERVICE_CLIENT_", frozen=True, hide_input_in_errors=True
    )

    token_url: str
    client_id: str
    # Compose passes "" when .env lacks it: refuse to start instead of failing every call.
    client_secret: Annotated[SecretStr, Field(min_length=1)]
    scopes: tuple[str, ...] = ()
    timeout_seconds: PositiveFloat = 5
    refresh_margin: Annotated[float, Field(gt=0, lt=1)] = 0.2


class _TokenResponse(BaseModel):
    # A half-valid body would otherwise put the token into the traceback.
    model_config = ConfigDict(hide_input_in_errors=True)

    access_token: str = Field(min_length=1)
    expires_in: PositiveInt


@dataclass(frozen=True, slots=True)
class _Cached:
    value: str
    refresh_at: datetime


class ServiceTokenProvider:
    """Fetches and caches this service's access token.

    One instance per process, shared by every caller: the lock makes concurrent callers wait for
    the single request in flight instead of each asking `core`.
    """

    def __init__(
        self,
        http: httpx.AsyncClient,
        settings: ServiceClientSettings,
        *,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self._http = http
        self._settings = settings
        self._clock = clock
        self._lock = asyncio.Lock()
        self._cached: _Cached | None = None

    async def token(self) -> str:
        """A valid access token, from the cache or fresh from `core`.

        Raises:
            ServiceTokenUnavailable: `core` cannot be reached or answered 5xx; try again later.
            ServiceTokenRejected: `core` refused the credentials or scopes; retrying will not help.
        """
        cached = self._fresh()
        if cached is not None:
            return cached
        # LEARN: kiểm tra lại sau khi lấy lock (double-checked): coroutine đứng chờ lock sẽ thấy
        # token mà coroutine đầu vừa lấy, nên 50 caller đồng thời chỉ gây 1 request.
        async with self._lock:
            cached = self._fresh()
            if cached is not None:
                return cached
            self._cached = await self._fetch()
            return self._cached.value

    def invalidate(self, token: str | None = None) -> None:
        """Drop the cached token; with `token`, only if the cache still holds that one.

        # WATCH: nhiều request cùng nhận 401 với token cũ; nếu mỗi cái xoá cache vô điều kiện thì
        # cái đến muộn sẽ xoá luôn token mới vừa lấy, và `auth/token` bị gọi dồn dập.
        """
        if token is None or (self._cached is not None and self._cached.value == token):
            self._cached = None

    def _fresh(self) -> str | None:
        cached = self._cached
        if cached is None or self._clock() >= cached.refresh_at:
            return None
        return cached.value

    async def _fetch(self) -> _Cached:
        settings = self._settings
        form = {
            "grant_type": GRANT_TYPE,
            "client_id": settings.client_id,
            "client_secret": settings.client_secret.get_secret_value(),
        }
        if settings.scopes:
            form["scope"] = " ".join(settings.scopes)
        started = self._clock()
        try:
            # WATCH: ghi đè auth mặc định của client; nếu client dùng chính ServiceTokenAuth thì
            # request lấy token sẽ tự gọi lại mình mãi.
            response = await self._http.post(
                settings.token_url, data=form, auth=NO_AUTH, timeout=settings.timeout_seconds
            )
        except httpx.HTTPError as err:
            message = f"token endpoint unreachable: {type(err).__name__}"
            raise ServiceTokenUnavailable(message) from err
        body = _parse(response)
        lifetime = timedelta(seconds=body.expires_in * (1 - settings.refresh_margin))
        return _Cached(value=body.access_token, refresh_at=started + lifetime)


def _parse(response: httpx.Response) -> _TokenResponse:
    status = response.status_code
    # WATCH: thông điệp lỗi chỉ có mã HTTP, không có form đã gửi (có secret).
    if status >= SERVER_ERROR or status == TOO_MANY_REQUESTS:
        message = f"token endpoint answered {status}"
        raise ServiceTokenUnavailable(message)
    if status >= CLIENT_ERROR:
        message = f"token endpoint refused the client ({status})"
        raise ServiceTokenRejected(message)
    try:
        return _TokenResponse.model_validate_json(response.content)
    except ValidationError as err:
        message = "token endpoint answered a malformed body"
        raise ServiceTokenUnavailable(message) from err


class ServiceTokenAuth(httpx.Auth):
    """Adds `Authorization: Bearer <service token>`; on a 401, gets a new token and retries once.

    A 401 usually means `core` restarted with a new signing key, so the cached token is dead.
    A second 401 is returned to the caller as is: looping would hammer `core`.
    """

    # Buffer the body so the retry can send it again.
    requires_request_body = True

    def __init__(self, provider: ServiceTokenProvider) -> None:
        self._provider = provider

    async def async_auth_flow(
        self, request: httpx.Request
    ) -> AsyncGenerator[httpx.Request, httpx.Response]:
        token = await self._provider.token()
        request.headers["Authorization"] = f"Bearer {token}"
        response = yield request
        if response.status_code == UNAUTHORIZED:
            self._provider.invalidate(token)
            request.headers["Authorization"] = f"Bearer {await self._provider.token()}"
            yield request

    def sync_auth_flow(self, request: httpx.Request) -> Generator[httpx.Request, httpx.Response]:
        _refuse_sync()
        yield request  # unreachable; makes this a generator like the base class


def _refuse_sync() -> NoReturn:
    message = "ServiceTokenAuth works only with httpx.AsyncClient"
    raise TypeError(message)
