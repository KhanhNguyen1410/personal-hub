"""Registry use case and the HTTP manifest fetcher."""

import asyncio
import time

import httpx
import pytest

from core.adapters.registry.manifests import MAX_MANIFEST_BYTES, HttpManifestFetcher
from core.application.registry import GetRegistry
from core.domain.registry import ServiceConfig, ServiceStatus
from hub_common.manifest import MenuItem, ServiceManifest

GOOD = ServiceManifest(name="demo", version="1", menu=[MenuItem(label="Demo", path="/hub/demo")])


def config(name: str, order: int = 10) -> ServiceConfig:
    url = f"http://{name}:8000"
    return ServiceConfig(name=name, url=url, title=name.title(), icon="x", order=order)


class FakeFetcher:
    def __init__(self, *, delay: float = 0.0, ok: bool = True) -> None:
        self.calls: list[str] = []
        self.delay = delay
        self.ok = ok

    async def fetch(self, url: str) -> ServiceManifest | None:
        self.calls.append(url)
        await asyncio.sleep(self.delay)
        return GOOD if self.ok else None


class Ticker:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


async def test_available_service_exposes_its_menu_and_unavailable_has_none() -> None:
    good, bad = FakeFetcher(), FakeFetcher(ok=False)
    registry = GetRegistry(entries=(config("a"),), fetcher=good)
    broken = GetRegistry(entries=(config("a"),), fetcher=bad)

    (ok,) = await registry()
    (down,) = await broken()

    assert ok.status is ServiceStatus.AVAILABLE
    assert [m.path for m in ok.menu] == ["/hub/demo"]
    assert down.status is ServiceStatus.UNAVAILABLE
    assert down.menu == ()


async def test_entries_are_sorted_by_order() -> None:
    registry = GetRegistry(
        entries=(config("late", 90), config("first", 0), config("mid", 10)), fetcher=FakeFetcher()
    )

    assert [e.name for e in await registry()] == ["first", "mid", "late"]


async def test_results_are_cached_for_15_seconds() -> None:
    fetcher, clock = FakeFetcher(), Ticker()
    registry = GetRegistry(entries=(config("a"),), fetcher=fetcher, clock=clock)

    await registry()
    clock.now += 14.9
    await registry()
    assert len(fetcher.calls) == 1

    clock.now += 0.2  # 15.1 s after the first fetch
    await registry()
    assert len(fetcher.calls) == 2


async def test_unavailable_results_are_cached_too() -> None:
    fetcher, clock = FakeFetcher(ok=False), Ticker()
    registry = GetRegistry(entries=(config("a"),), fetcher=fetcher, clock=clock)

    await registry()
    await registry()

    assert len(fetcher.calls) == 1  # a dead service must not cost 2 s per request


async def test_services_are_fetched_concurrently() -> None:
    registry = GetRegistry(
        entries=(config("a"), config("b"), config("c")), fetcher=FakeFetcher(delay=0.3)
    )
    started = time.monotonic()

    await registry()

    assert time.monotonic() - started < 0.6


def fetcher_for(handler: httpx.MockTransport, timeout: float = 2.0) -> HttpManifestFetcher:
    return HttpManifestFetcher(httpx.AsyncClient(transport=handler), timeout_seconds=timeout)


async def test_fetcher_parses_a_good_manifest() -> None:
    transport = httpx.MockTransport(lambda _: httpx.Response(200, content=GOOD.model_dump_json()))

    assert await fetcher_for(transport).fetch("http://demo:8000") == GOOD


async def test_unreachable_service_is_none_within_the_timeout() -> None:
    async def hang(_: httpx.Request) -> httpx.Response:
        await asyncio.sleep(30)
        return httpx.Response(200)

    started = time.monotonic()
    result = await fetcher_for(httpx.MockTransport(hang), timeout=0.2).fetch("http://demo:8000")

    assert result is None
    assert time.monotonic() - started < 1.0


async def test_connection_error_is_none() -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    assert await fetcher_for(httpx.MockTransport(refuse)).fetch("http://demo:8000") is None


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, content="not json"),
        httpx.Response(200, content='{"name": 1}'),
        httpx.Response(200, content="x" * (MAX_MANIFEST_BYTES + 1000)),
        httpx.Response(500, content=GOOD.model_dump_json()),
    ],
    ids=["not-json", "wrong-schema", "too-big", "status-500"],
)
async def test_malformed_manifest_marks_service_unavailable(response: httpx.Response) -> None:
    transport = httpx.MockTransport(lambda _: response)

    assert await fetcher_for(transport).fetch("http://demo:8000") is None
