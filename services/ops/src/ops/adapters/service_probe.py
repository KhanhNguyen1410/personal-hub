"""`ServiceProbe` over HTTP, inside the Compose network."""

from typing import Final

import httpx

PORT: Final = 8000
TIMEOUT_SECONDS: Final = 3


class HttpServiceProbe:
    def __init__(self, http: httpx.AsyncClient) -> None:
        self._http = http

    async def is_ready(self, component: str) -> bool:
        url = f"http://{component}:{PORT}/health/ready"
        try:
            response = await self._http.get(url, timeout=TIMEOUT_SECONDS)
        except httpx.TransportError:  # refused, no such name, too slow
            return False
        return response.is_success
