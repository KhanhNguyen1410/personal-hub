"""`POST /v1/auth/token`: the client credentials grant, for other services only.

Internal: the gateway has no route to it (ADR-010). Client authentication is
`client_secret_post`: `client_id` and `client_secret` ride in the form body.
"""

from collections.abc import Awaitable, Callable, Mapping
from urllib.parse import parse_qsl

from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from core.application.client_credentials import IssueServiceToken
from core.domain.errors import (
    InvalidClient,
    InvalidTokenRequest,
    ScopeNotAllowed,
    UnsupportedGrantType,
)
from hub_common.web import ProblemSpec
from hub_common.web.problems import problem_response

FORM_MEDIA_TYPE = "application/x-www-form-urlencoded"
GRANT_TYPE = "client_credentials"
NO_STORE = "no-store"
# A real request is ~150 bytes; the cap keeps a huge body from reaching argon2 or the parser.
MAX_FORM_BYTES = 4096
MAX_FORM_FIELDS = 8

# Each error is problem+json (§12.1) and also carries the OAuth `error` code (RFC 6749 §5.2).
OAUTH_ERRORS: dict[type[Exception], tuple[ProblemSpec, str]] = {
    InvalidClient: (
        ProblemSpec(status=401, slug="invalid-client", title="Invalid client"),
        "invalid_client",
    ),
    ScopeNotAllowed: (
        ProblemSpec(status=400, slug="invalid-scope", title="Invalid scope"),
        "invalid_scope",
    ),
    UnsupportedGrantType: (
        ProblemSpec(status=400, slug="unsupported-grant-type", title="Unsupported grant type"),
        "unsupported_grant_type",
    ),
    InvalidTokenRequest: (
        ProblemSpec(status=400, slug="invalid-request", title="Invalid token request"),
        "invalid_request",
    ),
}


class ServiceTokenResponse(BaseModel):
    access_token: str
    token_type: str = "Bearer"
    expires_in: int
    scope: str


def install_token_problems(app: FastAPI) -> None:
    def handler(
        spec: ProblemSpec, error: str
    ) -> Callable[[Request, Exception], Awaitable[JSONResponse]]:
        async def handle(request: Request, exc: Exception) -> JSONResponse:
            response = problem_response(
                request, spec=spec, detail=str(exc), extensions={"error": error}
            )
            response.headers["Cache-Control"] = NO_STORE
            return response

        return handle

    for exception_type, (spec, error) in OAUTH_ERRORS.items():
        app.add_exception_handler(exception_type, handler(spec, error))


def build_token_router(*, issue: IssueServiceToken) -> APIRouter:
    router = APIRouter(prefix="/v1/auth", tags=["auth"])

    @router.post("/token")
    async def token_endpoint(request: Request) -> JSONResponse:
        form = await read_form(request)
        if "grant_type" not in form:
            message = "grant_type is required"
            raise InvalidTokenRequest(message)
        if form["grant_type"] != GRANT_TYPE:
            raise UnsupportedGrantType
        client_id, client_secret = form.get("client_id"), form.get("client_secret")
        if not client_id or not client_secret:
            # RFC 6749 §5.2: no client authentication at all is `invalid_client` too.
            raise InvalidClient
        issued = await issue(
            client_id=client_id, client_secret=client_secret, scope=form.get("scope")
        )
        body = ServiceTokenResponse(
            access_token=issued.token,
            expires_in=issued.expires_in,
            scope=" ".join(sorted(issued.scopes)),
        )
        return JSONResponse(body.model_dump(), headers={"Cache-Control": NO_STORE})

    return router


async def read_form(request: Request) -> Mapping[str, str]:
    """The urlencoded body as a dict; every parameter at most once (RFC 6749 §3.2).

    # LEARN: tự đọc form bằng `urllib.parse` thay vì `fastapi.Form`, vì `Form` cần thêm package
    # `python-multipart` chỉ cho một endpoint có bốn trường.
    """
    media_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if media_type != FORM_MEDIA_TYPE:
        message = f"the body must be {FORM_MEDIA_TYPE}"
        raise InvalidTokenRequest(message)
    raw = await _read_capped(request)
    try:
        pairs = parse_qsl(
            raw.decode(),
            keep_blank_values=True,
            strict_parsing=True,
            max_num_fields=MAX_FORM_FIELDS,
        )
    except (UnicodeDecodeError, ValueError) as err:
        message = "the body is not a valid form"
        raise InvalidTokenRequest(message) from err
    form = dict(pairs)
    if len(form) != len(pairs):
        message = "a parameter is repeated"
        raise InvalidTokenRequest(message)
    return form


async def _read_capped(request: Request) -> bytes:
    body = b""
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_FORM_BYTES:
            message = f"the body is larger than {MAX_FORM_BYTES} bytes"
            raise InvalidTokenRequest(message)
    return body
