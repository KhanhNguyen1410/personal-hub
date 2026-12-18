"""Self-signed TLS certificate for the local gateway."""

import datetime as dt
import ipaddress
import sys
from collections.abc import Sequence
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

RSA_KEY_BITS = 2048
RSA_PUBLIC_EXPONENT = 65537
# LEARN: trình duyệt từ chối cert dài hơn 825 ngày (Apple) nên lấy đúng mức đó.
VALIDITY_DAYS = 825
KEY_MODE = 0o600
DEFAULT_HOSTS = ("localhost", "127.0.0.1")
DEFAULT_CERT = Path("var/certs/localhost.crt")
DEFAULT_KEY = Path("var/certs/localhost.key")


def _alt_name(host: str) -> x509.GeneralName:
    try:
        return x509.IPAddress(ipaddress.ip_address(host))
    except ValueError:
        return x509.DNSName(host)


def _build_cert(key: rsa.RSAPrivateKey, hosts: Sequence[str]) -> x509.Certificate:
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, hosts[0])])
    now = dt.datetime.now(dt.UTC)
    return (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now)
        .not_valid_after(now + dt.timedelta(days=VALIDITY_DAYS))
        .add_extension(x509.SubjectAlternativeName([_alt_name(h) for h in hosts]), critical=False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )


def ensure_self_signed_cert(cert: Path, key: Path, *, hosts: Sequence[str] = DEFAULT_HOSTS) -> bool:
    """Create the pair if either file is missing. Return False when it already existed."""
    if cert.exists() and key.exists():
        return False
    private_key = rsa.generate_private_key(RSA_PUBLIC_EXPONENT, RSA_KEY_BITS)
    cert.parent.mkdir(parents=True, exist_ok=True)
    # WATCH: tạo file với mode 0600 ngay từ đầu, không chmod sau, để key không có lúc nào đọc được.
    key.touch(mode=KEY_MODE)
    key.chmod(KEY_MODE)
    key.write_bytes(
        private_key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    cert.write_bytes(_build_cert(private_key, hosts).public_bytes(serialization.Encoding.PEM))
    return True


def main() -> None:
    created = ensure_self_signed_cert(DEFAULT_CERT, DEFAULT_KEY)
    sys.stdout.write(f"{'created' if created else 'kept'} {DEFAULT_CERT}\n")


if __name__ == "__main__":
    main()
