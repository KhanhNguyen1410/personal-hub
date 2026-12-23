"""Prometheus metrics of every service: the endpoint, HTTP timings and auth rejections.

WATCH: mỗi tổ hợp giá trị label là một chuỗi số riêng trong RAM của Prometheus. Không bao giờ dùng
id, path thật hay chữ do client gửi làm label (cardinality nổ).
"""

import time
from typing import Final

from prometheus_client import Counter, Histogram, start_http_server
from starlette.types import ASGIApp, Message, Receive, Scope, Send

UNMATCHED: Final = "unmatched"
OTHER_METHOD: Final = "other"
METHODS: Final = frozenset({"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"})
SERVER_ERROR: Final = 500
INVALID_TOKEN: Final = "invalid_token"
INSUFFICIENT_SCOPE: Final = "insufficient_scope"

# LEARN: histogram đếm số request rơi vào từng ngưỡng ("≤ 0.1 s", "≤ 0.25 s"…), nên cộng được giữa
# các process rồi mới tính p95. Lưu sẵn p95 của từng process thì không cộng được.
HTTP_DURATION: Final = Histogram(
    "hub_http_request_duration_seconds",
    "Time from the first byte of a request to the last byte of its answer.",
    ["method", "route", "status"],
    buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10),
)
AUTH_REJECTIONS: Final = Counter(
    "hub_auth_rejections_total", "Requests refused for their token (spec §3.4).", ["reason"]
)
# A series that appears only with its first event starts at 1, and `increase()` misses that event.
for _reason in (INVALID_TOKEN, INSUFFICIENT_SCOPE):
    AUTH_REJECTIONS.labels(reason=_reason)


def start_metrics_server(port: int | None) -> None:
    """Serve `/metrics` on its own port, in a daemon thread; None opens nothing.

    A port of its own, not a route of the app: the gateway routes to the app's port only, so
    metrics cannot be reached from outside.
    """
    if port is not None:
        start_http_server(port)


class HttpMetricsMiddleware:
    """Times every request, labelled by route template. Pure ASGI, like `RequestIdMiddleware`."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        # An app that raises before it answers ends as a 500, sent by the layer outside this one.
        status = SERVER_ERROR

        async def remember_status(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        started = time.perf_counter()
        try:
            await self.app(scope, receive, remember_status)
        finally:
            elapsed = time.perf_counter() - started
            method = scope["method"] if scope["method"] in METHODS else OTHER_METHOD
            HTTP_DURATION.labels(method, _route(scope), str(status)).observe(elapsed)


def _route(scope: Scope) -> str:
    """The template (`/v1/trades/{trade_id}`) the router left in the scope, if any matched."""
    return getattr(scope.get("route"), "path", None) or UNMATCHED
