"""The scan must never call a port closed because the scan itself did not work."""

import socket
from collections.abc import Iterator

import pytest

from hub_tools import port_scan
from hub_tools.port_scan import open_ports, parse_ports

LOCAL = "127.0.0.1"


@pytest.fixture
def listener() -> Iterator[int]:
    with socket.create_server((LOCAL, 0)) as server:
        yield server.getsockname()[1]


@pytest.fixture
def closed_port() -> int:
    with socket.create_server((LOCAL, 0)) as server:
        port: int = server.getsockname()[1]
    return port


def test_only_the_ports_that_answer_are_open(listener: int, closed_port: int) -> None:
    assert open_ports(LOCAL, [listener, closed_port], timeout=2) == frozenset({listener})


def test_a_port_that_never_answers_is_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    def silent(*_: object, **__: object) -> socket.socket:
        raise TimeoutError

    monkeypatch.setattr(socket, "create_connection", silent)

    assert open_ports(LOCAL, [80], timeout=0.1) == frozenset()


def test_an_unknown_name_is_an_error_and_not_a_closed_host() -> None:
    with pytest.raises(socket.gaierror):
        open_ports("no-such-host.invalid", [80], timeout=2)


def test_a_failure_of_this_machine_is_an_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def exhausted(*_: object, **__: object) -> socket.socket:
        raise OSError(24, "Too many open files")

    monkeypatch.setattr(socket, "create_connection", exhausted)

    with pytest.raises(OSError, match="Too many open files"):
        open_ports(LOCAL, [80], timeout=1)


@pytest.mark.parametrize(
    ("text", "ports"), [("80", [80]), ("80,443", [80, 443]), ("20-22,80", [20, 21, 22, 80])]
)
def test_ports_are_given_as_numbers_and_ranges(text: str, ports: list[int]) -> None:
    assert parse_ports(text) == ports


@pytest.mark.parametrize("text", ["", "0", "65536", "9-8", "ssh"])
def test_wrong_ports_are_refused(text: str) -> None:
    with pytest.raises(ValueError, match="port"):
        parse_ports(text)


def test_the_command_fails_when_another_port_is_open(
    listener: int, capsys: pytest.CaptureFixture[str]
) -> None:
    ports = ["--ports", str(listener)]

    assert port_scan.main([LOCAL, *ports, "--expect", str(listener)]) == 0
    assert port_scan.main([LOCAL, *ports, "--expect", "443"]) == 1
    assert str(listener) in capsys.readouterr().out
