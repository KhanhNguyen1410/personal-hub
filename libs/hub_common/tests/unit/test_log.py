import json
import logging

import pytest
import structlog
from httpx import AsyncClient

from hub_common.log import configure_logging


def last_json_line(output: str, event: str | None = None) -> dict[str, object]:
    entries: list[dict[str, object]] = [
        json.loads(line) for line in output.splitlines() if line.startswith("{")
    ]
    return [entry for entry in entries if event is None or entry["event"] == event][-1]


def test_log_line_is_json_with_utc_timestamp_and_level(
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure_logging(level="INFO")

    structlog.get_logger().info("hello", key="value")

    entry = last_json_line(capsys.readouterr().out)
    assert entry["event"] == "hello"
    assert entry["level"] == "info"
    assert entry["key"] == "value"
    assert str(entry["timestamp"]).endswith("Z")


def test_log_below_configured_level_is_dropped(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging(level="WARNING")

    structlog.get_logger().info("quiet")

    assert capsys.readouterr().out == ""


def test_console_mode_is_not_json(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging(json=False)

    structlog.get_logger().info("plain")

    assert not capsys.readouterr().out.startswith("{")


def test_stdlib_logging_goes_through_the_same_json_output(
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure_logging()

    logging.getLogger("uvicorn.error").warning("from stdlib")

    assert last_json_line(capsys.readouterr().out)["event"] == "from stdlib"


async def test_log_lines_carry_request_id(
    client: AsyncClient, capsys: pytest.CaptureFixture[str]
) -> None:
    configure_logging()

    response = await client.get("/boom")

    entry = last_json_line(capsys.readouterr().out, "unhandled_error")
    assert entry["request_id"] == response.headers["X-Request-Id"]


@pytest.mark.parametrize(
    "key", ["api_key", "OKX_API_SECRET", "passphrase", "OK-ACCESS-SIGN", "Authorization", "sign"]
)
def test_log_redacts_secret_looking_fields(capsys: pytest.CaptureFixture[str], key: str) -> None:
    configure_logging(level="INFO")

    structlog.get_logger().info("call", **{key: "super-secret-value", "symbol": "BTC"})

    entry = last_json_line(capsys.readouterr().out, "call")
    assert entry[key] == "***"
    assert entry["symbol"] == "BTC"
