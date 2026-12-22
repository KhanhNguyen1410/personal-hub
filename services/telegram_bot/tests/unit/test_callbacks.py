"""`callback_data` of the approval buttons: `ap:<32 hex>:<a|r>`, at most 64 bytes."""

import uuid

import pytest
from hypothesis import given
from hypothesis import strategies as st

from telegram_bot.domain.callbacks import Verdict, decode_callback, encode_callback
from telegram_bot.domain.errors import MalformedCallback

TELEGRAM_CALLBACK_LIMIT = 64


@given(st.uuids(), st.sampled_from(Verdict))
def test_callback_round_trips_and_fits_64_bytes(approval_id: uuid.UUID, verdict: Verdict) -> None:
    data = encode_callback(approval_id, verdict)

    assert len(data.encode()) <= TELEGRAM_CALLBACK_LIMIT
    assert decode_callback(data) == (approval_id, verdict)


@pytest.mark.parametrize(
    "data",
    [
        "ap:xyz:a",
        f"ap:{uuid.UUID(int=1).hex}:x",
        "",
        f"xx:{uuid.UUID(int=1).hex}:a",
        f"ap:{uuid.UUID(int=1).hex}:a:extra",
        f"ap:{uuid.UUID(int=0xABCDEF).hex.upper()}:a",
        f"ap:{uuid.UUID(int=1)}:a",  # dashed form is not what we encode
    ],
)
def test_malformed_callback_is_rejected(data: str) -> None:
    with pytest.raises(MalformedCallback):
        decode_callback(data)
