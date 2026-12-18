"""Fetch `GET <service>/manifest` over HTTP, defensively: any failure means "unavailable"."""

import asyncio

import httpx
import structlog
from pydantic import ValidationError

from hub_common.manifest import ServiceManifest

MAX_MANIFEST_BYTES = 64 * 1024
DEFAULT_TIMEOUT_SECONDS = 2.0
MANIFEST_PATH = "/manifest"

log = structlog.get_logger()


class HttpManifestFetcher:
    def __init__(
        self, client: httpx.AsyncClient, *, timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS
    ) -> None:
        self._client = client
        self._timeout = timeout_seconds

    async def fetch(self, url: str) -> ServiceManifest | None:
        try:
            # WATCH: một timeout tổng cho cả connect + đọc body; timeout của httpx chỉ giới hạn
            # từng bước nên server nhỏ giọt từng byte vẫn có thể giữ ta lâu.
            async with asyncio.timeout(self._timeout):
                body = await self._read(url + MANIFEST_PATH)
            return None if body is None else ServiceManifest.model_validate_json(body)
        except (TimeoutError, httpx.HTTPError, ValidationError) as err:
            log.warning("manifest_unavailable", url=url, error=type(err).__name__)
            return None

    async def _read(self, url: str) -> bytes | None:
        async with self._client.stream("GET", url) as response:
            if response.status_code != httpx.codes.OK:
                return None
            body = b""
            async for chunk in response.aiter_bytes():
                body += chunk
                if len(body) > MAX_MANIFEST_BYTES:
                    return None
            return body
