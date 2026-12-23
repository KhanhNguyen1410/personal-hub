import json
import logging
import logging.config
import subprocess
import sys

import pytest
import structlog
from httpx import AsyncClient
from uvicorn.config import LOGGING_CONFIG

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
    "key", ["api_key", "BYBIT_API_SECRET", "passphrase", "X-BAPI-SIGN", "Authorization", "sign"]
)
def test_log_redacts_secret_looking_fields(capsys: pytest.CaptureFixture[str], key: str) -> None:
    configure_logging(level="INFO")

    structlog.get_logger().info("call", **{key: "super-secret-value", "symbol": "BTC"})

    entry = last_json_line(capsys.readouterr().out, "call")
    assert entry[key] == "***"
    assert entry["symbol"] == "BTC"


def test_uvicorn_access_line_is_json_and_health_is_dropped(
    capsys: pytest.CaptureFixture[str],
) -> None:
    logging.config.dictConfig(LOGGING_CONFIG)  # what uvicorn does before it loads the app
    configure_logging()
    access = logging.getLogger("uvicorn.access")

    for path in ("/v1/me", "/health/ready", "/metrics"):
        access.info('%s - "%s %s HTTP/%s" %d', "10.0.0.1:5", "GET", path, "1.1", 200)

    (line,) = capsys.readouterr().out.splitlines()
    entry = json.loads(line)
    assert entry["event"] == '10.0.0.1:5 - "GET /v1/me HTTP/1.1" 200'
    assert entry["level"] == "info"


CRASHING_PROCESS = """
from hub_common.log import configure_logging
configure_logging()
def fail():
    raise RuntimeError("no database")
fail()
"""


def test_uncaught_exception_is_one_json_line_named_process_crashed() -> None:
    finished = subprocess.run(
        [sys.executable, "-c", CRASHING_PROCESS],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )

    (line,) = (finished.stdout + finished.stderr).splitlines()
    entry = json.loads(line)
    assert finished.returncode == 1
    assert (entry["event"], entry["level"]) == ("process_crashed", "critical")
    assert "RuntimeError: no database" in entry["exception"]


def test_keyboard_interrupt_is_not_reported_as_a_crash(
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure_logging()

    sys.excepthook(KeyboardInterrupt, KeyboardInterrupt(), None)

    assert "process_crashed" not in capsys.readouterr().out


async def test_unhandled_error_is_logged_once_although_uvicorn_logs_it_too(
    raising_client: AsyncClient, capsys: pytest.CaptureFixture[str]
) -> None:
    configure_logging()

    with pytest.raises(RuntimeError) as caught:
        await raising_client.get("/boom")
    # Uvicorn's own line for the same exception; it has no request id.
    logging.getLogger("uvicorn.error").error(
        "Exception in ASGI application\n", exc_info=caught.value
    )

    errors = [
        json.loads(line) for line in capsys.readouterr().out.splitlines() if '"error"' in line
    ]
    assert [entry["event"] for entry in errors] == ["unhandled_error"]
    assert errors[0]["request_id"]


def test_uvicorn_error_nobody_reported_is_kept(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging()

    logging.getLogger("uvicorn.error").error("Exception in ASGI application\n", exc_info=OSError())

    assert "Exception in ASGI application" in capsys.readouterr().out


DOCKER_LINE_LIMIT = 16 * 1024


def test_a_huge_traceback_stays_one_line_docker_does_not_split(
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure_logging()

    try:
        raise RuntimeError("bắt đầu " + "đ" * 40_000 + " kết thúc")  # noqa: TRY301
    except RuntimeError:
        structlog.get_logger().exception("activity_failed", request_id="kept")

    (line,) = capsys.readouterr().out.splitlines()
    entry = json.loads(line)
    assert len(line.encode()) < DOCKER_LINE_LIMIT
    assert (entry["event"], entry["request_id"]) == ("activity_failed", "kept")
    assert entry["exception"].startswith("Traceback")
    assert entry["exception"].endswith("kết thúc")


@pytest.mark.parametrize("level", [logging.ERROR, logging.CRITICAL])
def test_a_library_error_has_an_event_that_can_label_an_alert(
    capsys: pytest.CaptureFixture[str], level: int
) -> None:
    # `event` becomes an alert label and the text of the Telegram message.
    configure_logging()

    logging.getLogger("aiogram.dispatcher").log(level, "Failed to fetch updates - %s", "timeout 7")

    entry = last_json_line(capsys.readouterr().out)
    assert entry["event"] == "library_error:aiogram.dispatcher"
    assert entry["message"] == "Failed to fetch updates - timeout 7"


def test_the_row_values_postgres_quotes_are_not_logged(
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure_logging()
    message = 'null value in column "name"\nDETAIL:  Failing row contains (7, $argon2id$abc).'

    try:
        raise RuntimeError(message)  # noqa: TRY301
    except RuntimeError as err:
        structlog.get_logger().exception("unhandled_error", error=str(err))

    out = capsys.readouterr().out
    assert "argon2id" not in out
    assert "null value in column" in out
