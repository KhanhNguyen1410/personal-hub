"""A small FastAPI app that exercises the shared web pieces."""

import logging
from collections.abc import AsyncIterator, Iterator

import pytest
import structlog
from fastapi import FastAPI, HTTPException
from httpx import ASGITransport, AsyncClient
from pydantic import BaseModel

from hub_common.correlation import request_id_from_baggage
from hub_common.testing.tokens import DEFAULT_ISSUER, TokenFactory
from hub_common.testing.tracing import spans
from hub_common.web import ProblemSpec, RequestIdMiddleware, install_problem_handlers

__all__ = ["spans"]


class ThingNotFoundError(Exception):
    pass


class SecretLeakError(RuntimeError):
    def __init__(self) -> None:
        super().__init__("db password=hunter2")


class Item(BaseModel):
    quantity: int


def build_app() -> FastAPI:
    app = FastAPI()
    app.add_middleware(RequestIdMiddleware)
    install_problem_handlers(
        app,
        {
            ThingNotFoundError: ProblemSpec(
                status=404, slug="thing-not-found", title="Thing not found"
            )
        },
    )

    @app.get("/ok")
    async def ok() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/baggage")
    async def read_baggage() -> dict[str, str | None]:
        return {"request_id": request_id_from_baggage()}

    @app.get("/boom-mapped")
    async def boom_mapped() -> None:
        raise ThingNotFoundError("thing 7 not found")  # noqa: TRY003

    @app.get("/boom-http")
    async def boom_http() -> None:
        raise HTTPException(status_code=403, detail="no entry")

    @app.get("/boom")
    async def boom() -> None:
        raise SecretLeakError

    @app.post("/items")
    async def create_item(item: Item) -> Item:
        return item

    return app


@pytest.fixture(autouse=True)
def reset_logging() -> Iterator[None]:
    """`configure_logging` changes global state; undo it so no test sees another's handler."""
    yield
    structlog.reset_defaults()
    structlog.contextvars.clear_contextvars()
    logging.getLogger().handlers.clear()


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    # WATCH: raise_app_exceptions=False để lỗi lạ đi qua handler 500 như ở production.
    transport = ASGITransport(app=build_app(), raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as http:
        yield http


@pytest.fixture
async def raising_client() -> AsyncIterator[AsyncClient]:
    """Like `client`, but an unhandled error comes back out of the app, as uvicorn sees it."""
    transport = ASGITransport(app=build_app())
    async with AsyncClient(transport=transport, base_url="http://test") as http:
        yield http


@pytest.fixture
def factory() -> TokenFactory:
    return TokenFactory(issuer=DEFAULT_ISSUER)
