"""What must never appear in a recorded workflow history (Review Focus 5).

LEARN: history là JSON nhưng payload của activity nằm dạng base64, nên `grep` trên file không thấy
gì. Phải giải mã từng chuỗi base64 rồi mới quét.
WATCH: không đọc `var/secrets/`: quét theo hình dạng của key và chữ ký, không so với giá trị thật.
"""

import base64
import binascii
import json
import re
from collections.abc import Iterator
from typing import Final

FORBIDDEN: Final = (
    re.compile(r"(?i)bybit_api|api[_-]?key|api[_-]?secret|passphrase|x-bapi|ok-access"),
    re.compile(r"(?<![0-9a-fA-F])[0-9a-fA-F]{64}(?![0-9a-fA-F])"),  # HMAC-SHA256 signature
    # A Bybit key is 18 characters and its secret 36, mixing cases and digits.
    re.compile(
        r"(?<![A-Za-z0-9])(?=[A-Za-z0-9]*[a-z])(?=[A-Za-z0-9]*[A-Z])(?=[A-Za-z0-9]*\d)"
        r"(?:[A-Za-z0-9]{36}|[A-Za-z0-9]{18})(?![A-Za-z0-9])"
    ),
    re.compile(r"eyJ[A-Za-z0-9_-]{10,}\.eyJ"),  # a service token
    re.compile(r"/home/|/Users/"),  # a developer's machine, e.g. from a stack trace
)


def _strings(node: object) -> Iterator[str]:
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for key, value in node.items():
            yield str(key)
            yield from _strings(value)
    elif isinstance(node, list):
        for item in node:
            yield from _strings(item)


def _decoded(text: str) -> str | None:
    try:
        return base64.b64decode(text, validate=True).decode()
    except binascii.Error, ValueError:
        return None


def leaks(history_json: str) -> list[str]:
    """Every forbidden match in the history, plain or inside a base64 string."""
    found: list[str] = []
    for text in _strings(json.loads(history_json)):
        for candidate in (text, _decoded(text)):
            if candidate is not None:
                found += [m.group(0) for p in FORBIDDEN for m in p.finditer(candidate)]
    return found
