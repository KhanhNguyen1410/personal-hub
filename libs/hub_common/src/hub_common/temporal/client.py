"""Open a Temporal client with a deadline."""

import asyncio

from temporalio.client import Client

from hub_common.temporal.settings import TemporalSettings


class TemporalUnavailable(Exception):  # noqa: N818 - the name the plan's interface fixes
    """The Temporal frontend could not be reached in time."""


async def connect(settings: TemporalSettings) -> Client:
    """Connect to the frontend, or raise `TemporalUnavailable` within the configured timeout."""
    try:
        # WATCH: Client.connect không có timeout riêng; server im lặng thì nó chờ mãi.
        async with asyncio.timeout(settings.connect_timeout_seconds):
            return await Client.connect(settings.address, namespace=settings.namespace)
    # LEARN: SDK (lõi Rust) báo lỗi kết nối bằng RuntimeError, không có lớp riêng.
    except (TimeoutError, RuntimeError) as err:
        message = f"Temporal is unreachable at {settings.address}"
        raise TemporalUnavailable(message) from err
