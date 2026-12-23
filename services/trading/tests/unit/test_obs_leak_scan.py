"""The leak scan of the observability smoke ignores what third-party images print, nothing more."""

import json

import pytest
from history_secrets import leaks
from obs_smoke import without_ids, without_vendor_constants

KEY_SHAPED = "NotARealKey0000001"  # the shape of a Bybit key: 18 letters and digits, mixed


@pytest.mark.parametrize(
    "line",
    [
        '{"logging-call-at":"/home/runner/work/temporal/temporal/service/reader.go:457"}',
        '{"logging-call-at":"/home/runner/go/pkg/mod/go.temporal.io/sdk@v1.49.0/log.go:41"}',
        "CREATE INDEX by_temporal_datetime_02 ON executions_visibility (TemporalDatetime02)",
        "only use X25519MLKEM768, SecP384r1MLKEM1024 or MLKEM1024 in curvePreferences",
    ],
)
def test_constants_of_third_party_images_are_not_reported(line: str) -> None:
    assert leaks(json.dumps(without_vendor_constants(line))) == []


@pytest.mark.parametrize(
    "line",
    [
        f"token {KEY_SHAPED} SecP384r1MLKEM1024",
        "File /home/someone/personal-hub/services/trading/worker.py",
        "File /home/runner/work/personal-hub/personal-hub/services/trading/worker.py",
    ],
)
def test_a_key_or_a_developer_path_is_still_reported(line: str) -> None:
    assert leaks(json.dumps(without_vendor_constants(line)))


def test_random_span_ids_are_dropped_and_attributes_are_still_scanned() -> None:
    ids = {"traceId": f"A04+{KEY_SHAPED}==", "spanId": "x", "parentSpanId": "y"}
    attribute = {"key": "url.path", "value": {"stringValue": KEY_SHAPED}}
    trace = {"batches": [{"spans": [{**ids, "attributes": [attribute]}]}]}

    assert leaks(json.dumps(without_ids(trace))) == [KEY_SHAPED]
