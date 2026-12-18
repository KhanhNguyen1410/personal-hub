"""CSRF defence for the endpoints that use the refresh cookie."""

from collections.abc import Awaitable, Callable

from fastapi import Request

from core.domain.errors import OriginNotAllowed


def require_allowed_origin(public_origin: str) -> Callable[[Request], Awaitable[None]]:
    """Dependency factory: `Origin` must equal the Hub's own origin exactly.

    LEARN: SameSite=Strict đã chặn phần lớn CSRF; kiểm Origin là lớp thứ hai, phòng trình duyệt
    cũ hoặc cấu hình cookie sai. So sánh bằng chuỗi nguyên văn (không `startswith`) để
    `https://localhost:8443.evil.example` không lọt.
    """

    async def check(request: Request) -> None:
        if request.headers.get("Origin") != public_origin:
            raise OriginNotAllowed

    return check
