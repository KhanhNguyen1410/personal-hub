"""Self-signed certificate for the local gateway."""

import stat
from pathlib import Path

from cryptography import x509

from hub_tools.certs import ensure_self_signed_cert


def _paths(tmp_path: Path) -> tuple[Path, Path]:
    return tmp_path / "certs" / "localhost.crt", tmp_path / "certs" / "localhost.key"


def test_creates_cert_with_localhost_san(tmp_path: Path) -> None:
    cert, key = _paths(tmp_path)

    created = ensure_self_signed_cert(cert, key)

    san = x509.load_pem_x509_certificate(cert.read_bytes()).extensions.get_extension_for_class(
        x509.SubjectAlternativeName
    )
    assert created is True
    assert "localhost" in san.value.get_values_for_type(x509.DNSName)
    assert "127.0.0.1" in [str(ip) for ip in san.value.get_values_for_type(x509.IPAddress)]


def test_never_overwrites_existing_cert(tmp_path: Path) -> None:
    cert, key = _paths(tmp_path)
    ensure_self_signed_cert(cert, key)
    before = (cert.read_bytes(), key.read_bytes())

    created = ensure_self_signed_cert(cert, key)

    assert created is False
    assert (cert.read_bytes(), key.read_bytes()) == before


def test_private_key_is_owner_only(tmp_path: Path) -> None:
    cert, key = _paths(tmp_path)

    ensure_self_signed_cert(cert, key)

    assert stat.S_IMODE(key.stat().st_mode) == 0o600


def test_cert_is_valid_for_825_days(tmp_path: Path) -> None:
    cert, key = _paths(tmp_path)

    ensure_self_signed_cert(cert, key)

    parsed = x509.load_pem_x509_certificate(cert.read_bytes())
    assert (parsed.not_valid_after_utc - parsed.not_valid_before_utc).days == 825
