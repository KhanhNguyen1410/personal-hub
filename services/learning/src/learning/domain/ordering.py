"""Where a card goes between two neighbours in a column.

LEARN: vị trí là số nguyên cách nhau GAP. Chèn giữa hai thẻ chỉ cần ghi một dòng (lấy trung bình),
không phải đánh số lại cả cột; chỉ khi hết khe mới đánh số lại.
"""

from typing import Final

GAP: Final = 65_536


def position_between(before: int | None, after: int | None) -> int | None:
    """A position strictly between `before` and `after`, or None when there is no room.

    Args:
        before: Position of the card above the slot; None at the top of the column.
        after: Position of the card below the slot; None at the bottom of the column.
    """
    if before is None and after is None:
        return 0
    if before is None:
        assert after is not None  # narrows the type: both None was handled above
        return after - GAP
    if after is None:
        return before + GAP
    middle = (before + after) // 2
    return None if middle == before else middle
