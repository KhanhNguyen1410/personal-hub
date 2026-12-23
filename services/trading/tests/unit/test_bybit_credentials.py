"""A credential that cannot be sent in a header is refused at start, without being quoted."""

import traceback

import pytest
from pydantic import ValidationError

from trading.secrets import BybitCredentials


@pytest.mark.parametrize(
    "value",
    ["FAKEKEY123\nFAKESECRET456", "FAKE KEY123", "FAKEKEY123é", ""],
    ids=["two-lines", "space", "not-ascii", "empty"],
)
def test_a_credential_no_header_can_carry_is_refused(value: str) -> None:
    with pytest.raises(ValidationError) as caught:
        BybitCredentials(bybit_api_key=value, bybit_api_secret="fine-secret")

    printed = "".join(traceback.format_exception(caught.value))
    assert "FAKE" not in printed
    assert "api_key" in printed


def test_an_ordinary_credential_is_accepted() -> None:
    credentials = BybitCredentials(bybit_api_key="aB3-_xyz", bybit_api_secret="Zy9+/=")

    assert credentials.api_secret.get_secret_value() == "Zy9+/="
