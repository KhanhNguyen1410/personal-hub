"""Which TCP ports of a server answer, seen from outside (P6 Task 5 and 9).

Reading the firewall rules proves little, because Docker adds its own. Knocking on every port does.
Run it from a machine that reaches the server the way a stranger would, not over Tailscale:

    uv run python -m hub_tools.port_scan staging.ndk-studio.tech --expect 80,443
"""

import argparse
import errno
import socket
import sys
from collections.abc import Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from typing import Final

LAST_PORT: Final = 65535
ALL_PORTS: Final = f"1-{LAST_PORT}"
WORKERS: Final = 800  # below the usual limit of 1024 open files
TIMEOUT_SECONDS: Final = 2.0


def open_ports(host: str, ports: Iterable[int], *, timeout: float) -> frozenset[int]:
    """The ports of `host` that accept a TCP connection within `timeout` seconds.

    Raises:
        OSError: the scan did not work (unknown name, no route, no free sockets), so nothing is
            known about the ports.
    """
    ports = list(ports)
    # Once: hundreds of threads asking for the same name at a time overwhelm the resolver.
    address = str(socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)[0][4][0])
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        answers = list(pool.map(lambda port: _knock(address, port, timeout), ports))
    found = frozenset(port for port, answer in zip(ports, answers, strict=True) if answer is True)
    # WATCH: nhà mạng chặn vài cổng (7547, 30005) và trả "no route" riêng cho chúng. Chỉ tin đó là
    # "đóng" khi có cổng khác nối được; không thì chính đường tới máy chủ đang hỏng.
    unreachable = next((answer for answer in answers if isinstance(answer, OSError)), None)
    if unreachable and not found:
        raise unreachable
    return found


def _knock(host: str, port: int, timeout: float) -> bool | OSError:
    """Whether the port accepts, or the error when something on the way has no route to it."""
    # WATCH: chỉ hai lỗi này nghĩa là "cổng đóng". Bắt cả OSError thì mất mạng cũng thành "an toàn".
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except TimeoutError, ConnectionRefusedError:
        return False
    except OSError as err:
        if err.errno != errno.EHOSTUNREACH:
            raise
        return err


def parse_ports(text: str) -> list[int]:
    """`22,80,8000-8010` as numbers.

    Raises:
        ValueError: not a port, or a range that runs backwards.
    """
    ports: list[int] = []
    for part in text.split(","):
        first, _, last = part.partition("-")
        if not first.isdecimal() or not (last or first).isdecimal():
            message = f"not a port or a range of ports: {part!r}"
            raise ValueError(message)
        start, end = int(first), int(last or first)
        if not 1 <= start <= end <= LAST_PORT:
            message = f"ports go from 1 to {LAST_PORT}, smallest first: {part!r}"
            raise ValueError(message)
        ports += range(start, end + 1)
    return ports


def _text(ports: Iterable[int]) -> str:
    return ", ".join(str(port) for port in sorted(ports)) or "none"


def main(argv: Sequence[str]) -> int:
    """Exit 0 when exactly the expected ports are open, 1 otherwise."""
    parser = argparse.ArgumentParser(prog="port-scan", description="Knock on the ports of a host.")
    parser.add_argument("host")
    parser.add_argument("--ports", type=parse_ports, default=ALL_PORTS, help=f"[{ALL_PORTS}]")
    parser.add_argument("--expect", type=parse_ports, help="fail unless exactly these are open")
    parser.add_argument("--timeout", type=float, default=TIMEOUT_SECONDS, help="seconds per port")
    options = parser.parse_args(argv)
    try:
        found = open_ports(options.host, options.ports, timeout=options.timeout)
    except OSError as err:
        sys.stderr.write(f"port-scan: cannot scan {options.host}: {err}\n")
        return 1
    sys.stdout.write(f"open on {options.host}: {_text(found)}\n")
    if options.expect is not None and found != set(options.expect):
        sys.stderr.write(f"port-scan: expected {_text(options.expect)}\n")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
