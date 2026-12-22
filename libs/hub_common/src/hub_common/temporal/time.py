"""The business time zone. Every stored or transmitted datetime stays in UTC."""

from datetime import date, datetime
from typing import Final
from zoneinfo import ZoneInfo

BUSINESS_TZ: Final = ZoneInfo("Asia/Ho_Chi_Minh")


def business_date(moment: datetime) -> date:
    """The calendar day `moment` falls on in Ho Chi Minh City."""
    if moment.tzinfo is None:
        message = "business_date needs a datetime with a timezone"
        raise ValueError(message)
    # LEARN: 17:30 UTC đã là ngày hôm sau ở UTC+7; lấy .date() của bản UTC là sai một ngày.
    return moment.astimezone(BUSINESS_TZ).date()
