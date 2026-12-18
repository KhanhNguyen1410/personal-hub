"""Request id middleware: one id per request, in the response header and in every log line."""

from contextvars import ContextVar
from typing import Final
from uuid import UUID, uuid4

import structlog
from starlette.types import ASGIApp, Message, Receive, Scope, Send

REQUEST_ID_HEADER: Final = "X-Request-Id"
# Key in the ASGI scope: the exception handlers of Starlette's outermost layer run after this
# middleware has returned, so they cannot read the ContextVar any more.
SCOPE_KEY: Final = "hub.request_id"
UUID_TEXT_LENGTH: Final = 36

request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)


def accept_or_create(candidate: str | None) -> str:
    """Keep a well-formed incoming id, otherwise make a fresh one."""
    # WATCH: không tin header từ client: id đi thẳng vào log, nên chỉ nhận UUID chuẩn 36 ký tự.
    if candidate is not None and len(candidate) == UUID_TEXT_LENGTH:
        try:
            return str(UUID(candidate))
        except ValueError:
            pass
    return str(uuid4())


class RequestIdMiddleware:
    """Pure ASGI middleware (no `BaseHTTPMiddleware`).

    # WATCH: BaseHTTPMiddleware chạy app trong task khác nên contextvar không sang được,
    # và nó chậm hơn với response streaming.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        incoming = dict(scope["headers"]).get(REQUEST_ID_HEADER.lower().encode())
        request_id = accept_or_create(incoming.decode("latin-1") if incoming else None)
        scope[SCOPE_KEY] = request_id
        token = request_id_var.set(request_id)
        structlog.contextvars.bind_contextvars(request_id=request_id)

        async def send_with_header(message: Message) -> None:
            if message["type"] == "http.response.start":
                name = REQUEST_ID_HEADER.lower().encode()
                headers: list[tuple[bytes, bytes]] = message.setdefault("headers", [])
                # Lỗi 500 đã tự gắn header ở handler (nó chạy ngoài middleware này).
                if all(existing != name for existing, _ in headers):
                    headers.append((name, request_id.encode()))
            await send(message)

        try:
            await self.app(scope, receive, send_with_header)
        finally:
            request_id_var.reset(token)
            structlog.contextvars.unbind_contextvars("request_id")
