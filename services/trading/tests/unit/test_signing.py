"""OKX request signature: Base64(HMAC-SHA256(secret, timestamp + METHOD + path + body))."""

from datetime import UTC, datetime, timedelta, timezone

from pydantic import SecretStr

from trading.adapters.okx.signing import okx_timestamp, sign

TIMESTAMP = "2020-12-08T09:08:57.715Z"
SECRET = SecretStr("test-secret")


def test_signature_matches_okx_documented_example() -> None:
    # Expected values come from `openssl dgst -sha256 -hmac test-secret -binary | base64` over the
    # prehash string of the OKX docs example (GET /api/v5/account/balance?ccy=BTC).
    signature = sign(
        secret=SECRET,
        timestamp=TIMESTAMP,
        method="GET",
        request_path="/api/v5/account/balance?ccy=BTC",
        body="",
    )

    assert signature == "5KlCItRxE039QKll2OJlbYeUcSiPGR/z10UR7bbl68o="


def test_post_signature_covers_exact_body_bytes() -> None:
    body = '{"instId":"BTC-USDT","lever":"5","mgnMode":"isolated"}'
    expected = "lP9iBBpxhlL3eFjP7QLB+Vc1emnyh9w5squ2tUZRORs="

    signature = sign(
        secret=SECRET,
        timestamp=TIMESTAMP,
        method="POST",
        request_path="/api/v5/account/set-leverage",
        body=body,
    )
    spaced = sign(
        secret=SECRET,
        timestamp=TIMESTAMP,
        method="POST",
        request_path="/api/v5/account/set-leverage",
        body=body.replace(",", ", "),
    )

    assert signature == expected
    assert spaced != expected


def test_timestamp_is_utc_iso_with_milliseconds_and_z() -> None:
    now = datetime(2020, 12, 8, 9, 8, 57, 715_123, tzinfo=UTC)

    assert okx_timestamp(now) == TIMESTAMP


def test_timestamp_converts_other_timezones_to_utc() -> None:
    local = datetime(2020, 12, 8, 16, 8, 57, 715_000, tzinfo=timezone(timedelta(hours=7)))

    assert okx_timestamp(local) == TIMESTAMP
