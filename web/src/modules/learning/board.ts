import type { InfiniteData } from "@tanstack/react-query";
import { ProblemError } from "../../hub/auth/problem";
import type { Page, Task, TaskStatus } from "./api";

export type Column = InfiniteData<Page<Task>, unknown>;

export const COLUMNS: { status: TaskStatus; title: string }[] = [
  { status: "todo", title: "Cần làm" },
  { status: "doing", title: "Đang làm" },
  { status: "done", title: "Xong" },
];

/** Where the button on a card sends it. A finished task has none. */
export const NEXT_STEP: Record<TaskStatus, { to: TaskStatus; label: string } | null> = {
  todo: { to: "doing", label: "Bắt đầu" },
  doing: { to: "done", label: "Xong" },
  done: null,
};

export const NO_PERMISSION = "Tài khoản chưa có quyền, hãy đăng nhập lại.";
const INSUFFICIENT_SCOPE = "insufficient-scope";

export const tasksKey = ["learning", "tasks"] as const;
export const columnKey = (status: TaskStatus) => [...tasksKey, status] as const;
export const notesKey = ["learning", "notes"] as const;
export const noteKey = (id: string) => ["learning", "note", id] as const;
export const documentsKey = ["learning", "documents"] as const;
export const taskKey = (id: string) => ["learning", "task", id] as const;

/** The text a user sees for a failed call: a missing scope has its own advice. */
export function errorText(error: unknown, fallback: string): string {
  return error instanceof ProblemError && error.slug === INSUFFICIENT_SCOPE
    ? NO_PERMISSION
    : fallback;
}

export function itemsOf(column: Column | undefined): Task[] {
  return column?.pages.flatMap((page) => page.items) ?? [];
}

// LEARN: hai hàm dưới giữ nguyên cách chia trang. React Query tải lại đúng số trang đang có trong cache,
// nên gộp hết vào một trang thì lần tải lại sau làm mất phần đã bấm "Tải thêm".
export function withoutTask(column: Column, id: string): Column {
  const pages = column.pages.map((page) => ({
    ...page,
    items: page.items.filter((task) => task.id !== id),
  }));
  return { ...column, pages };
}

/** Put a task at `index`, counted over all the pages that are loaded. */
export function withTask(column: Column, task: Task, index: number): Column {
  let before = index;
  let placed = false;
  const pages = column.pages.map((page, at) => {
    const isLast = at === column.pages.length - 1;
    if (placed || (before > page.items.length && !isLast)) {
      before -= page.items.length;
      return page;
    }
    placed = true;
    return { ...page, items: page.items.toSpliced(before, 0, task) };
  });
  return { ...column, pages };
}

export function isOverdue(task: Task, day: string): boolean {
  return task.status !== "done" && task.due_date !== null && task.due_date < day;
}

/** When a task is due, as seen on `day` (`YYYY-MM-DD`); null when it has no date. */
export function dueText(task: Task, day: string): string | null {
  if (task.due_date === null) return null;
  if (task.due_date === day && task.status !== "done") return "Hạn hôm nay";
  const [year, month, date] = task.due_date.split("-");
  const when = day.startsWith(`${year}-`) ? `${date}/${month}` : `${date}/${month}/${year}`;
  return isOverdue(task, day) ? `Quá hạn từ ${when}` : `Hạn ${when}`;
}
