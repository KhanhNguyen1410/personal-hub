"""One round of checks over everything that is watched."""

import asyncio
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime

from ops.application.components import TASK_QUEUES, Component
from ops.application.errors import ProbeUnavailable
from ops.application.ports import ServiceProbe, StatusStore, WorkerProbe
from ops.domain.health import ComponentStatus, is_polling, next_status

Clock = Callable[[], datetime]


@dataclass(frozen=True, slots=True, kw_only=True)
class CheckHealth:
    """Check every watched component and store its new status.

    Raises `ProbeUnavailable` when Temporal does not answer; then nothing is stored, and the page
    shows statuses that grow old instead of workers that look dead.
    """

    workers: WorkerProbe
    services: ServiceProbe
    statuses: StatusStore
    watched: tuple[Component, ...]
    clock: Clock

    async def __call__(self, *, since: datetime | None = None) -> tuple[ComponentStatus, ...]:
        """Args:
        since: When this round started. If its statuses are stored already, they are returned.
        """
        previous = await self.statuses.read()
        # WATCH: Temporal chạy lại activity khi mất câu trả lời, kể cả lúc đã lưu xong. Đếm tiếp thì
        # một lần hỏng thành hai, và worker bị coi là chết chỉ sau một lượt kiểm.
        if since is not None and (done := self._stored_since(previous, since)):
            return done
        now = self.clock()
        problems = await self._problems(now)
        found = tuple(
            next_status(previous.get(name), component=name.value, problem=problem, now=now)
            for name, problem in problems.items()
        )
        # WATCH: đọc rồi ghi, nên hai lượt kiểm chạy cùng lúc sẽ đếm sai `misses`. Schedule
        # `ops.health-check` dùng overlap SKIP để chỉ có một lượt.
        await self.statuses.save(found)
        return found

    def _stored_since(
        self, previous: Mapping[str, ComponentStatus], since: datetime
    ) -> tuple[ComponentStatus, ...]:
        stored = [previous[name] for name in self.watched if name in previous]
        complete = len(stored) == len(self.watched)
        return tuple(stored) if complete and all(s.checked_at >= since for s in stored) else ()

    async def _problems(self, now: datetime) -> dict[Component, str | None]:
        unavailable: ExceptionGroup[ProbeUnavailable] | None = None
        try:
            # JAVA≈: StructuredTaskScope: một nhánh lỗi thì huỷ các nhánh kia, ra khỏi khối là
            # mọi nhánh đã dừng hẳn.
            async with asyncio.TaskGroup() as group:
                tasks = {
                    name: group.create_task(self._problem_of(name, now)) for name in self.watched
                }
        # LEARN: TaskGroup luôn bọc lỗi trong ExceptionGroup; `except*` lấy đúng loại cần ra.
        except* ProbeUnavailable as errors:
            unavailable = errors
        if unavailable is not None:
            message = "Temporal did not answer: nothing is known about the workers"
            raise ProbeUnavailable(message) from unavailable
        return {name: task.result() for name, task in tasks.items()}

    async def _problem_of(self, component: Component, now: datetime) -> str | None:
        queue = TASK_QUEUES.get(component)
        if queue is None:
            return None if await self.services.is_ready(component.value) else "not ready"
        last_poll = await self.workers.last_poll(queue)
        if is_polling(last_poll, now):
            return None
        if last_poll is None:
            return "no poller"
        return f"last poll {(now - last_poll).total_seconds():.0f} s ago"
