"""The morning plan (P3): what is due today, what is overdue, and how to say it."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Final

NO_TASKS: Final = "Hôm nay không có task đến hạn"
KEEP_DATES: Final = "Giữ nguyên hạn"
# A Telegram message is read on a phone: past this many lines per group, only a count.
MAX_LISTED: Final = 10
# Below core's 4,000-character body and Telegram's 4,096 (title and icon included).
MAX_SUMMARY_CHARS: Final = 3500
# A title longer than this is cut in the summary: 2 groups x 10 lines x 150 < 3,500.
MAX_TITLE_CHARS: Final = 150


@dataclass(frozen=True, slots=True, kw_only=True)
class TaskRef:
    """A task not done yet, with a due date."""

    id: uuid.UUID
    title: str
    due_date: date


@dataclass(frozen=True, slots=True, kw_only=True)
class MorningPlan:
    today: date
    due_today: tuple[TaskRef, ...]
    overdue: tuple[TaskRef, ...]


def build_morning_plan(tasks: Sequence[TaskRef], today: date) -> MorningPlan:
    ordered = sorted(tasks, key=lambda task: (task.due_date, task.title))
    return MorningPlan(
        today=today,
        due_today=tuple(task for task in ordered if task.due_date == today),
        overdue=tuple(task for task in ordered if task.due_date < today),
    )


def summary_text(plan: MorningPlan) -> str:
    if not plan.due_today and not plan.overdue:
        return NO_TASKS
    groups = []
    if plan.due_today:
        groups.append(_group("Đến hạn hôm nay", [_short(task.title) for task in plan.due_today]))
    if plan.overdue:
        lines = [f"{_short(task.title)} (hạn {task.due_date:%d/%m})" for task in plan.overdue]
        groups.append(_group("Quá hạn", lines))
    # WATCH: core trả 422 cho body > 4 000 ký tự, activity coi 4xx là lỗi vĩnh viễn: workflow fail.
    return "\n\n".join(groups)[:MAX_SUMMARY_CHARS]


def _short(title: str) -> str:
    return title if len(title) <= MAX_TITLE_CHARS else f"{title[: MAX_TITLE_CHARS - 1]}…"


def _group(heading: str, lines: list[str]) -> str:
    shown = [f"- {line}" for line in lines[:MAX_LISTED]]
    if len(lines) > MAX_LISTED:
        shown.append(f"- … và {len(lines) - MAX_LISTED} task khác")
    return f"{heading} ({len(lines)}):\n" + "\n".join(shown)


def reschedule_title(count: int) -> str:
    return f"Dời {count} task quá hạn sang hôm nay"
