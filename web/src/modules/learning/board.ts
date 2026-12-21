import type { InfiniteData } from "@tanstack/react-query";
import { ProblemError } from "../../hub/auth/problem";
import type { Page, Task, TaskStatus } from "./api";

export type Column = InfiniteData<Page<Task>, unknown>;

export const COLUMNS: { status: TaskStatus; title: string }[] = [
  { status: "todo", title: "Cần làm" },
  { status: "doing", title: "Đang làm" },
  { status: "done", title: "Xong" },
];

export const NO_PERMISSION = "Tài khoản chưa có quyền, hãy đăng nhập lại.";
const INSUFFICIENT_SCOPE = "insufficient-scope";

export const columnKey = (status: TaskStatus) => ["learning", "tasks", status] as const;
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

/** Rebuild a column around `items`, keeping the cursor of the last page it had loaded. */
export function withItems(column: Column | undefined, items: Task[]): Column {
  const last = column?.pages.at(-1);
  return {
    pages: [{ items, next_cursor: last?.next_cursor ?? null }],
    pageParams: [column?.pageParams[0] ?? null],
  };
}

/** Local calendar day as `YYYY-MM-DD`, the same shape as the API's `due_date`. */
export function today(now: Date = new Date()): string {
  const pad = (value: number) => String(value).padStart(2, "0");
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}

export function isOverdue(task: Task, now: Date = new Date()): boolean {
  return task.status !== "done" && task.due_date !== null && task.due_date < today(now);
}
