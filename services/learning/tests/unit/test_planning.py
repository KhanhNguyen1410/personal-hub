"""The morning plan: which tasks are due today, which are overdue, and what the message says."""

import uuid
from datetime import date

from learning.domain.planning import (
    MAX_LISTED,
    MAX_SUMMARY_CHARS,
    NO_TASKS,
    TaskRef,
    build_morning_plan,
    reschedule_title,
    summary_text,
)

TODAY = date(2026, 12, 22)


def ref(title: str, due: date) -> TaskRef:
    return TaskRef(id=uuid.uuid4(), title=title, due_date=due)


def test_due_yesterday_is_overdue_and_due_today_is_due_today() -> None:
    yesterday, today = ref("A", date(2026, 12, 21)), ref("B", TODAY)

    plan = build_morning_plan([today, yesterday], TODAY)

    assert (plan.due_today, plan.overdue) == ((today,), (yesterday,))


def test_tasks_due_later_are_left_out() -> None:
    plan = build_morning_plan([ref("later", date(2026, 12, 23))], TODAY)

    assert (plan.due_today, plan.overdue) == ((), ())


def test_overdue_tasks_come_oldest_first() -> None:
    newer, older = ref("n", date(2026, 12, 20)), ref("o", date(2026, 12, 1))

    assert build_morning_plan([newer, older], TODAY).overdue == (older, newer)


def test_empty_plan_says_there_is_nothing_due() -> None:
    assert summary_text(build_morning_plan([], TODAY)) == NO_TASKS


def test_summary_lists_both_groups_with_counts() -> None:
    plan = build_morning_plan([ref("Đọc sách", TODAY), ref("Ôn SQL", date(2026, 12, 20))], TODAY)

    assert summary_text(plan) == (
        "Đến hạn hôm nay (1):\n- Đọc sách\n\nQuá hạn (1):\n- Ôn SQL (hạn 20/12)"
    )


def test_long_lists_are_cut_with_a_count_of_the_rest() -> None:
    plan = build_morning_plan([ref(f"t{i}", TODAY) for i in range(MAX_LISTED + 3)], TODAY)

    assert summary_text(plan).endswith("\n- … và 3 task khác")


def test_reschedule_title_counts_the_tasks() -> None:
    assert reschedule_title(2) == "Dời 2 task quá hạn sang hôm nay"


def test_summary_of_a_full_day_with_longest_titles_fits_a_notification() -> None:
    # core caps a notification body at 4,000 characters; Telegram a message at 4,096.
    longest = "x" * 200
    tasks = [ref(longest, TODAY) for _ in range(15)] + [
        ref(longest, date(2026, 12, 1)) for _ in range(15)
    ]

    text = summary_text(build_morning_plan(tasks, TODAY))

    assert len(text) <= MAX_SUMMARY_CHARS < 4000
