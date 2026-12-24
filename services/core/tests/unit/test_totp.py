"""One-time passwords (RFC 6238), and the QR codes that carry their secret."""

import base64
import io
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, unquote, urlparse

import pyotp
import pytest

from core.adapters.qr import print_qr, qr_data_uri
from core.adapters.totp import TotpCodes

# RFC 6238 appendix B: the shared secret "12345678901234567890" and its code at T=59 s.
RFC_SECRET = base64.b32encode(b"12345678901234567890").decode()
AT_59S = datetime(1970, 1, 1, 0, 0, 59, tzinfo=UTC)
NOW = datetime(2026, 12, 23, 9, 0, 5, tzinfo=UTC)
STEP = int(NOW.timestamp()) // 30


@pytest.fixture
def codes() -> TotpCodes:
    return TotpCodes("hub.example.com")


def code_at(moment: datetime) -> str:
    return pyotp.TOTP(RFC_SECRET).at(moment)


def test_the_rfc_6238_vector_matches(codes: TotpCodes) -> None:
    assert codes.matching_step(RFC_SECRET, "287082", now=AT_59S) == 1


def test_current_code_matches_its_step(codes: TotpCodes) -> None:
    assert codes.matching_step(RFC_SECRET, code_at(NOW), now=NOW) == STEP


@pytest.mark.parametrize("drift", [-1, 1])
def test_one_step_of_drift_is_accepted(codes: TotpCodes, drift: int) -> None:
    code = code_at(NOW + timedelta(seconds=30 * drift))

    assert codes.matching_step(RFC_SECRET, code, now=NOW) == STEP + drift


@pytest.mark.parametrize("drift", [-2, 2])
def test_two_steps_of_drift_are_rejected(codes: TotpCodes, drift: int) -> None:
    code = code_at(NOW + timedelta(seconds=30 * drift))

    assert codes.matching_step(RFC_SECRET, code, now=NOW) is None


@pytest.mark.parametrize("code", ["000000", "", "12345", "１２３４５６"])
def test_wrong_code_does_not_match(codes: TotpCodes, code: str) -> None:
    assert codes.matching_step(RFC_SECRET, code, now=NOW) is None


def test_every_secret_is_new_and_has_160_bits(codes: TotpCodes) -> None:
    first, second = codes.new_secret(), codes.new_secret()

    assert first != second
    assert len(first) == 32  # base32: 5 bits a character


def test_uri_names_the_user_and_the_host(codes: TotpCodes) -> None:
    uri = urlparse(codes.uri(RFC_SECRET, "khanh"))

    # Dev and staging can sit in the same authenticator app, so the host tells them apart.
    assert unquote(uri.path) == "/Personal Hub:khanh@hub.example.com"
    assert parse_qs(uri.query)["secret"] == [RFC_SECRET]


def test_qr_code_is_an_inline_image() -> None:
    assert qr_data_uri("otpauth://totp/x").startswith("data:image/svg+xml")


def test_qr_code_prints_as_text() -> None:
    out = io.StringIO()

    print_qr("otpauth://totp/x", out)

    assert len(out.getvalue().splitlines()) > 10
