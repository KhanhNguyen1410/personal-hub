"""RFC 9457 problem details for every service."""

from collections.abc import Mapping
from dataclasses import dataclass
from http import HTTPStatus
from typing import Any, Final

import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from hub_common.log import mark_reported
from hub_common.web.request_id import REQUEST_ID_HEADER, SCOPE_KEY

PROBLEM_MEDIA_TYPE: Final = "application/problem+json"
TYPE_PREFIX: Final = "urn:hub:problem:"
INTERNAL_ERROR_DETAIL: Final = "Unexpected error"

log = structlog.get_logger()


@dataclass(frozen=True, slots=True, kw_only=True)
class ProblemSpec:
    """How one exception type is shown to clients."""

    status: int
    slug: str
    title: str


def problem_response(
    request: Request,
    *,
    spec: ProblemSpec,
    detail: Any,
    extensions: Mapping[str, Any] | None = None,
) -> JSONResponse:
    """Build one problem+json response.

    Args:
        request: The request being answered.
        spec: Status, slug and title.
        detail: Human-readable detail; never put secrets here.
        extensions: Extra members (RFC 9457 §3.2), e.g. which readiness checks failed.

    Returns:
        The response, with the request id echoed in a header.
    """
    request_id = request.scope.get(SCOPE_KEY)
    body: dict[str, Any] = {
        **(extensions or {}),
        "type": f"{TYPE_PREFIX}{spec.slug}",
        "title": spec.title,
        "status": spec.status,
        "detail": detail,
        "instance": request.url.path,
        "request_id": request_id,
    }
    headers = {REQUEST_ID_HEADER: request_id} if request_id else None
    return JSONResponse(
        body, status_code=spec.status, media_type=PROBLEM_MEDIA_TYPE, headers=headers
    )


def install_problem_handlers(app: FastAPI, mapping: Mapping[type[Exception], ProblemSpec]) -> None:
    """Make every error of `app` a problem+json response.

    Args:
        app: The FastAPI app.
        mapping: Domain exception types and how to show them. Subclasses match too.
    """
    # JAVA≈: giống @ControllerAdvice + ProblemDetail của Spring 6.

    def mapped_handler(spec: ProblemSpec) -> Any:
        async def handle(request: Request, exc: Exception) -> JSONResponse:
            return problem_response(request, spec=spec, detail=str(exc))

        return handle

    # LEARN: đăng ký từng loại exception (thay vì một handler `Exception` rồi tự tra bảng):
    # handler của `Exception` nằm ở lớp ngoài cùng của Starlette và exception vẫn bị ném lại,
    # còn handler theo loại chạy ở lớp trong, nên response vẫn đi qua middleware.
    for exception_type, spec in mapping.items():
        app.add_exception_handler(exception_type, mapped_handler(spec))

    async def handle_http(request: Request, exc: Exception) -> JSONResponse:
        assert isinstance(exc, StarletteHTTPException)  # narrows the type for mypy
        title = HTTPStatus(exc.status_code).phrase
        spec = ProblemSpec(status=exc.status_code, slug=f"http-{exc.status_code}", title=title)
        return problem_response(request, spec=spec, detail=exc.detail)

    async def handle_validation(request: Request, exc: Exception) -> JSONResponse:
        assert isinstance(exc, RequestValidationError)
        # WATCH: không đưa `input` của pydantic vào detail: nó lặp lại dữ liệu client gửi lên.
        detail = [
            {
                "loc": [str(part) for part in error["loc"]],
                "msg": error["msg"],
                "type": error["type"],
            }
            for error in exc.errors()
        ]
        spec = ProblemSpec(status=422, slug="validation-error", title="Validation error")
        return problem_response(request, spec=spec, detail=detail)

    async def handle_unexpected(request: Request, exc: Exception) -> JSONResponse:
        # WATCH: handler này chạy sau khi middleware request id đã trả về, nên bind id bằng tay.
        log.exception("unhandled_error", request_id=request.scope.get(SCOPE_KEY), exc_info=exc)
        mark_reported(exc)
        spec = ProblemSpec(status=500, slug="internal-error", title="Internal error")
        return problem_response(request, spec=spec, detail=INTERNAL_ERROR_DETAIL)

    app.add_exception_handler(StarletteHTTPException, handle_http)
    app.add_exception_handler(RequestValidationError, handle_validation)
    app.add_exception_handler(Exception, handle_unexpected)
