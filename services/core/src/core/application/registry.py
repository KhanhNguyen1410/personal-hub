"""Build the menu: ask every service for its manifest, remember the answer for a while."""

import asyncio
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from core.application.ports import ManifestFetcher
from core.domain.registry import MenuLink, RegistryEntry, ServiceConfig, ServiceStatus
from hub_common.manifest import ServiceManifest

CACHE_SECONDS = 15.0


@dataclass(slots=True, kw_only=True)
class GetRegistry:
    entries: tuple[ServiceConfig, ...]
    fetcher: ManifestFetcher
    cache_seconds: float = CACHE_SECONDS
    clock: Callable[[], float] = time.monotonic
    # name -> (cached until, entry)
    _cache: dict[str, tuple[float, RegistryEntry]] = field(default_factory=dict, init=False)

    async def __call__(self) -> list[RegistryEntry]:
        now = self.clock()
        stale = [c for c in self.entries if self._cache.get(c.name, (0.0, None))[0] <= now]
        # LEARN: TaskGroup chạy các lần gọi song song và chờ tất cả; ba service treo 2 s mỗi cái
        # vẫn chỉ tốn ~2 s, không phải 6 s. `fetch` không ném exception nên không ai huỷ ai.
        async with asyncio.TaskGroup() as group:
            tasks = {c.name: group.create_task(self.fetcher.fetch(c.url)) for c in stale}
        for config in stale:
            entry = _entry(config, tasks[config.name].result())
            # LEARN: cache cả kết quả `unavailable`, để service chết không làm mỗi request chờ 2 s.
            self._cache[config.name] = (now + self.cache_seconds, entry)
        return sorted((self._cache[c.name][1] for c in self.entries), key=lambda e: e.order)


def _entry(config: ServiceConfig, manifest: ServiceManifest | None) -> RegistryEntry:
    available = manifest is not None
    menu = tuple(MenuLink(label=i.label, path=i.path) for i in manifest.menu) if manifest else ()
    return RegistryEntry(
        name=config.name,
        title=config.title,
        icon=config.icon,
        order=config.order,
        status=ServiceStatus.AVAILABLE if available else ServiceStatus.UNAVAILABLE,
        menu=menu,
    )
