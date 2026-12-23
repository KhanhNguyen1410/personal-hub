"""HTTP client for calls between our own services."""

from typing import Any

import httpx

from hub_common.correlation import request_id_var
from hub_common.otel import instrument_client
from hub_common.web.request_id import REQUEST_ID_HEADER


async def _add_request_id(request: httpx.Request) -> None:
    request_id = request_id_var.get()
    if request_id is not None:
        request.headers[REQUEST_ID_HEADER] = request_id


def internal_client(**kwargs: Any) -> httpx.AsyncClient:
    """An AsyncClient for calls to our own services: adds X-Request-Id when one is bound,
    and joins the current trace.

    Never for a third party (the exchange): our ids are none of its business.

    Args:
        kwargs: Passed to `httpx.AsyncClient`; request hooks of the caller still run.
    """
    # JAVA≈: ClientHttpRequestInterceptor gắn MDC vào RestTemplate/WebClient.
    client = httpx.AsyncClient(**kwargs)
    client.event_hooks["request"].append(_add_request_id)
    instrument_client(client)
    return client
