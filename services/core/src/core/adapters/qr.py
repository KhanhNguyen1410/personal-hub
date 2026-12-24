"""Draw the QR code an authenticator app scans."""

from typing import TextIO

import segno

SVG_SCALE = 5


def qr_data_uri(content: str) -> str:
    """An SVG for `<img src>`; the Hub's CSP allows images from `data:`."""
    return segno.make(content, micro=False).svg_data_uri(scale=SVG_SCALE)


def print_qr(content: str, out: TextIO) -> None:
    segno.make(content, micro=False).terminal(out, compact=True)
