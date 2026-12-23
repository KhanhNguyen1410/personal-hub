"""Open a Temporal client with a deadline."""

import asyncio
from typing import Final

from temporalio.client import Client
from temporalio.contrib.opentelemetry import TracingInterceptor
from temporalio.contrib.pydantic import pydantic_data_converter
from temporalio.converter import DataConverter

from hub_common.temporal.settings import TemporalSettings

# LEARN: converter mặc định không biết `date`, `UUID`; bản pydantic biết. Client, worker và
# replayer phải dùng CÙNG converter, nếu không payload đọc ra sai kiểu.
DATA_CONVERTER: Final[DataConverter] = pydantic_data_converter


class TemporalUnavailable(Exception):  # noqa: N818 - the name the plan's interface fixes
    """The Temporal frontend could not be reached in time."""


async def connect(settings: TemporalSettings) -> Client:
    """Connect to the frontend, or raise `TemporalUnavailable` within the configured timeout."""
    try:
        # WATCH: Client.connect không có timeout riêng; server im lặng thì nó chờ mãi.
        async with asyncio.timeout(settings.connect_timeout_seconds):
            return await Client.connect(
                settings.address,
                namespace=settings.namespace,
                data_converter=DATA_CONVERTER,
                # WATCH: worker dùng lại interceptor của client; đăng ký thêm ở Worker thì mỗi span
                # hiện hai lần.
                interceptors=[TracingInterceptor()],
            )
    # LEARN: SDK (lõi Rust) báo lỗi kết nối bằng RuntimeError, không có lớp riêng.
    except (TimeoutError, RuntimeError) as err:
        message = f"Temporal is unreachable at {settings.address}"
        raise TemporalUnavailable(message) from err
