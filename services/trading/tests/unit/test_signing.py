"""Bybit v5 signature: hex(HMAC-SHA256(secret, timestamp + api_key + recv_window + payload))."""

from pydantic import SecretStr

from trading.adapters.bybit.signing import sign

SECRET = SecretStr("test-secret")
API_KEY = "XXXXXXXXXX"  # the placeholder key of the Bybit docs examples
RECV_WINDOW = 5000


def test_get_signature_matches_the_documented_plaintext() -> None:
    # Plaintext from https://bybit-exchange.github.io/docs/v5/guide (GET example). The docs'
    # own signature uses a secret they do not publish, so the expected hex is computed
    # independently with `openssl dgst -sha256 -hmac test-secret` over that exact plaintext.
    signature = sign(
        secret=SECRET,
        timestamp_ms=1658384314791,
        api_key=API_KEY,
        recv_window_ms=RECV_WINDOW,
        payload="category=option&symbol=BTC-29JUL22-25000-C",
    )

    assert signature == "236d8f7132d3e4c8bad803010e296f3d07211356e54c01455b26c8229a682297"


def test_post_signature_covers_the_exact_body_string() -> None:
    body = '{"category":"option"}'

    signature = sign(
        secret=SECRET,
        timestamp_ms=1658385579423,
        api_key=API_KEY,
        recv_window_ms=RECV_WINDOW,
        payload=body,
    )
    spaced = sign(
        secret=SECRET,
        timestamp_ms=1658385579423,
        api_key=API_KEY,
        recv_window_ms=RECV_WINDOW,
        payload='{"category": "option"}',
    )

    assert signature == "e3676a46a81cbb68938e1360c1721d99c7d824982e24877c5a81229a3086c247"
    assert spaced != signature
