"""OKX v5 request signature."""

import base64
import hashlib
import hmac
from datetime import UTC, datetime

from pydantic import SecretStr


def okx_timestamp(now: datetime) -> str:
    """ISO 8601 UTC with milliseconds, e.g. `2020-12-08T09:08:57.715Z`."""
    return now.astimezone(UTC).isoformat(timespec="milliseconds").removesuffix("+00:00") + "Z"


def sign(  # noqa: PLR0913 - keyword-only; the five fields are the OKX prehash
    *, secret: SecretStr, timestamp: str, method: str, request_path: str, body: str
) -> str:
    """Base64(HMAC-SHA256(secret, timestamp + METHOD + path + body)).

    WATCH: `body` must be the exact string that goes on the wire (OKX hashes the bytes it
    receives), and for GET the query string belongs to `request_path`, not `body`.
    """
    prehash = f"{timestamp}{method.upper()}{request_path}{body}"
    digest = hmac.new(secret.get_secret_value().encode(), prehash.encode(), hashlib.sha256).digest()
    return base64.b64encode(digest).decode()
