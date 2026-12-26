import { Link } from "@tanstack/react-router";
import { useDay, vietnamDay } from "../../hub/time";
import { Section } from "../../hub/ui/Section";
import { StateMessage } from "../../hub/ui/StateMessage";
import type { Task } from "./api";
import { errorText } from "./board";
import { cardsAbove, type Finished, useFinished, useOpenTasks, useToggleDone } from "./openTasks";

const isDue = (day: string) => (task: Task) => task.due_date !== null && task.due_date <= day;

/** Dates are `YYYY-MM-DD`, so the order of the letters is the order of the days. */
function byDueDate(a: Task, b: Task): number {
  return `${a.due_date} ${a.created_at} ${a.id}`.localeCompare(
    `${b.due_date} ${b.created_at} ${b.id}`,
  );
}

function dueText(due: string, day: string): string {
  if (due === day) return "Hạn hôm nay";
  const [, month, date] = due.split("-");
  return `Quá hạn từ ${date}/${month}`;
}

interface RowProps {
  task: Task;
  day: string;
  /** Set when the task was finished here; undefined while it is open. */
  finished: Finished | undefined;
  open: Task[];
  remember: (entry: Finished) => void;
}

function TodayRow({ task, day, finished, open, remember }: RowProps) {
  const toggle = useToggleDone(remember);
  const done = finished !== undefined;

  function onPress() {
    // Không dùng `disabled`: nút đang được focus mà bị khoá thì người dùng bàn phím mất chỗ đứng.
    if (toggle.isPending) return;
    toggle.mutate({ done: !done, was: finished ?? { task, above: cardsAbove(open, task) } });
  }
  return (
    <li className="today__row" data-done={done}>
      <button
        type="button"
        className="today__circle"
        aria-pressed={done}
        aria-label={`Xong: ${task.title}`}
        onClick={onPress}
      >
        <svg viewBox="0 0 24 24" aria-hidden="true">
          <path d="M5 12.5l4.5 4.5L19 7.5" />
        </svg>
      </button>
      <div>
        <Link to="/learning/tasks/$taskId" params={{ taskId: task.id }} className="today__title">
          {task.title}
        </Link>
        <span className="today__due">{dueText(task.due_date ?? day, day)}</span>
        {toggle.isError && (
          <span role="alert" className="state--error">
            {errorText(toggle.error, "Không lưu được, thử lại.")}
          </span>
        )}
      </div>
    </li>
  );
}

function TodayList({ open }: { open: Task[] }) {
  const day = useDay(vietnamDay);
  const { finished, remember } = useFinished();
  const openIds = new Set(open.map((task) => task.id));
  const due = open.filter(isDue(day));
  const done = [...finished.values()].filter(({ task }) => !openIds.has(task.id));
  const rows = [...due, ...done.map(({ task }) => task)].sort(byDueDate);

  return (
    <Section title="Việc hôm nay" note={rows.length > 0 && leftText(due.length)}>
      {rows.length === 0 && <StateMessage kind="empty">Không có việc nào tới hạn.</StateMessage>}
      <ul className="today">
        {rows.map((task) => (
          <TodayRow
            key={task.id}
            task={task}
            day={day}
            finished={openIds.has(task.id) ? undefined : finished.get(task.id)}
            open={open}
            remember={remember}
          />
        ))}
      </ul>
    </Section>
  );
}

function leftText(count: number): string {
  return count > 0 ? `Còn ${count} việc` : "Xong hết rồi";
}

/** Open tasks due today or earlier, the longest overdue first. */
export function Today() {
  const open = useOpenTasks();
  if (open.data) return <TodayList open={open.data} />;
  return (
    <Section title="Việc hôm nay">
      {open.isError ? (
        <StateMessage kind="error">
          {errorText(open.error, "Không tải được việc từ Learning.")}
        </StateMessage>
      ) : (
        <StateMessage kind="loading">Đang tải…</StateMessage>
      )}
    </Section>
  );
}
