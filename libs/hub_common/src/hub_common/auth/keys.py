"""Where a service gets the public key that matches a token's `kid`."""

import asyncio
import time
from collections.abc import Callable, Mapping
from typing import Any, Protocol

import httpx
import jwt
import structlog

from hub_common.auth.errors import InvalidToken, KeysUnavailable

log = structlog.get_logger()

RSA_KEY_TYPE = "RSA"


class KeySource(Protocol):
    async def get_key(self, kid: str) -> jwt.PyJWK:
        """Return the public key for `kid`, or raise `InvalidToken`."""
        ...


class StaticKeySource:
    """Fixed keys. `core` uses it for its own keys so it never calls itself over HTTP."""

    def __init__(self, keys: Mapping[str, jwt.PyJWK]) -> None:
        self._keys = dict(keys)

    async def get_key(self, kid: str) -> jwt.PyJWK:
        try:
            return self._keys[kid]
        except KeyError as err:
            raise InvalidToken() from err


def parse_rsa_keys(document: Any) -> dict[str, jwt.PyJWK]:
    """Pick the usable RSA keys from a JWKS document; skip anything else."""
    keys: dict[str, jwt.PyJWK] = {}
    entries = document.get("keys", []) if isinstance(document, dict) else []
    for entry in entries:
        # WATCH: chỉ nhận RSA, để một key EC/oct lạ trong JWKS không thành đường tấn công.
        if not isinstance(entry, dict) or entry.get("kty") != RSA_KEY_TYPE:
            continue
        kid = entry.get("kid")
        if not isinstance(kid, str):
            continue
        try:
            keys[kid] = jwt.PyJWK(entry)
        except jwt.PyJWTError:
            log.warning("jwks_key_skipped", kid=kid)
    return keys


class JWKSClient:
    """Fetches and caches the JWKS of `core`.

    # JAVA≈: NimbusJwtDecoder.withJwkSetUri(...), nhưng có stale-if-error và giới hạn refresh.
    """

    def __init__(  # noqa: PLR0913 - the spec fixes this signature; timings are keyword-only
        self,
        http: httpx.AsyncClient,
        url: str,
        *,
        ttl_seconds: float = 300,
        min_refresh_interval_seconds: float = 30,
        cold_retry_seconds: float = 1,
        timeout_seconds: float = 2,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._http = http
        self._url = url
        self._ttl = ttl_seconds
        self._min_interval = min_refresh_interval_seconds
        self._cold_interval = cold_retry_seconds
        self._timeout = timeout_seconds
        self._clock = clock
        self._keys: dict[str, jwt.PyJWK] = {}
        self._fetched_at: float | None = None
        self._last_attempt: float | None = None
        self._lock = asyncio.Lock()

    async def get_key(self, kid: str) -> jwt.PyJWK:
        if kid in self._keys and not self._expired():
            return self._keys[kid]
        async with self._lock:
            # Another task may have refreshed while this one waited for the lock.
            if not (kid in self._keys and not self._expired()) and self._may_refresh():
                await self._refresh()
        # LEARN: stale-if-error: khoá hết TTL mà refresh lỗi thì vẫn dùng khoá cũ (G2),
        # nên `core` chết không làm các service khác từ chối token còn hạn.
        if self._fetched_at is None:
            # LEARN: chưa có khoá nào là lỗi phía ta (503); kid lạ khi đã có khoá mới là 401.
            raise KeysUnavailable
        try:
            return self._keys[kid]
        except KeyError as err:
            raise InvalidToken() from err

    def _expired(self) -> bool:
        return self._fetched_at is None or self._clock() - self._fetched_at >= self._ttl

    def _may_refresh(self) -> bool:
        # WATCH: kid lạ gửi liên tục không được biến thành tải JWKS liên tục.
        # Chưa có khoá nào thì thử lại dày hơn (1 s), để service lên trước core không từ chối
        # mọi request suốt 30 s.
        last = self._last_attempt
        interval = self._cold_interval if self._fetched_at is None else self._min_interval
        return last is None or self._clock() - last >= interval

    async def _refresh(self) -> None:
        self._last_attempt = self._clock()
        try:
            response = await self._http.get(self._url, timeout=self._timeout)
            response.raise_for_status()
            keys = parse_rsa_keys(response.json())
        except (httpx.HTTPError, ValueError) as err:
            log.warning("jwks_refresh_failed", url=self._url, error=type(err).__name__)
            return
        if not keys:
            # WATCH: 200 mà không có khoá dùng được thì giữ khoá cũ (stale-if-error).
            log.warning("jwks_refresh_empty", url=self._url)
            return
        self._keys = keys
        self._fetched_at = self._clock()
