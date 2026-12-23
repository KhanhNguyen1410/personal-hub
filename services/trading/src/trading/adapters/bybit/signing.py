"""Bybit v5 request signature."""

import hashlib
import hmac

from pydantic import SecretStr


def sign(  # noqa: PLR0913 - the five parts of Bybit's plaintext; all keyword-only
    *, secret: SecretStr, timestamp_ms: int, api_key: str, recv_window_ms: int, payload: str
) -> str:
    """Lowercase hex of HMAC-SHA256(secret, timestamp + api_key + recv_window + payload).

    WATCH: `payload` là query string (GET) hoặc thân JSON (POST) ĐÚNG như được gửi đi; Bybit băm
    các byte nó nhận, nên một dấu cách thừa là sai chữ ký (10004).
    """
    prehash = f"{timestamp_ms}{api_key}{recv_window_ms}{payload}"
    return hmac.new(
        secret.get_secret_value().encode(), prehash.encode(), hashlib.sha256
    ).hexdigest()
