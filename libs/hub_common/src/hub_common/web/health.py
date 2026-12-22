"""Liveness and readiness probes. Not versioned and not routed by the gateway."""

import asyncio
from collections.abc import Awaitable, Callable, Mapping
from typing import Final, Literal

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from hub_common.web.problems import ProblemSpec, problem_response

type ReadinessCheck = Callable[[], Awaitable[None]]
type CheckResult = Literal["ok", "fail"]

NOT_READY: Final = ProblemSpec(status=503, slug="not-ready", title="Service not ready")


class ReadinessError(Exception):
    """A readiness check found its dependency unusable.

    # WATCH: message chỉ để log; response chỉ nói tên check nào fail, không lộ host hay user DB.
    """


async def _run(check: ReadinessCheck, timeout_seconds: float) -> CheckResult:
    try:
        async with asyncio.timeout(timeout_seconds):
            await check()
    except ReadinessError, TimeoutError:
        return "fail"
    return "ok"


def health_router(*, checks: Mapping[str, ReadinessCheck], timeout_seconds: float) -> APIRouter:
    """Build `GET /health/live` and `GET /health/ready`.

    Args:
        checks: Named readiness checks; each raises `ReadinessError` when its dependency is down.
        timeout_seconds: Longest one check may take; a slower check counts as failed.

    Returns:
        The router. Ready is 200 with every check's result, or 503 `not-ready` problem+json
        with the same `checks` member.
    """
    router = APIRouter(prefix="/health", tags=["health"])

    @router.get("/live")
    async def live() -> dict[str, str]:
        # LEARN: liveness chỉ trả lời "process còn sống"; chạm DB ở đây thì DB chết sẽ làm
        # orchestrator restart cả service, mà restart không sửa được DB.
        return {"status": "ok"}

    @router.get("/ready", response_model=None)
    async def ready(request: Request) -> dict[str, object] | JSONResponse:
        # LEARN: chạy các check song song, nên tổng thời gian chờ ≈ một timeout, không phải N.
        names = list(checks)
        outcomes = await asyncio.gather(*(_run(checks[n], timeout_seconds) for n in names))
        results = dict(zip(names, outcomes, strict=True))
        if "fail" in outcomes:
            failed = ", ".join(n for n, r in results.items() if r == "fail")
            return problem_response(
                request,
                spec=NOT_READY,
                detail=f"not ready: {failed}",
                extensions={"checks": results},
            )
        return {"status": "ok", "checks": results}

    return router
