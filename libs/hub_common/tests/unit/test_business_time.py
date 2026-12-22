"""The business time zone used to decide which day something belongs to."""

from datetime import UTC, date, datetime

import pytest

from hub_common.temporal.time import business_date


def test_business_date_uses_ho_chi_minh() -> None:
    # 17:30 UTC is 00:30 the next day in Ho Chi Minh City (UTC+7).
    moment = datetime(2026, 12, 21, 17, 30, tzinfo=UTC)

    assert business_date(moment) == date(2026, 12, 22)


def test_business_date_rejects_naive_datetime() -> None:
    with pytest.raises(ValueError, match="timezone"):
        business_date(datetime(2026, 12, 21, 17, 30))  # noqa: DTZ001
