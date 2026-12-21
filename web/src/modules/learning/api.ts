import { apiFetch } from "../../hub/auth/api";

export type TaskStatus = "todo" | "doing" | "done";

export interface Task {
  id: string;
  title: string;
  description: string;
  status: TaskStatus;
  due_date: string | null;
  version: number;
  created_at: string;
  updated_at: string;
}

export interface Page<T> {
  items: T[];
  next_cursor: string | null;
}

export interface TaskInput {
  title: string;
  description: string;
  due_date: string | null;
}

const BASE = "/api/learning/v1";

/** JSON in, JSON out, through `apiFetch` (bearer token, refresh on 401, ProblemError on errors). */
export async function apiJson<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body !== undefined) headers.set("Content-Type", "application/json");
  const response = await apiFetch(`${BASE}${path}`, { ...init, headers });
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

function send(method: string, body: unknown): RequestInit {
  return { method, body: JSON.stringify(body) };
}

export function listTasks(status: TaskStatus, cursor: string | null = null): Promise<Page<Task>> {
  const query = new URLSearchParams({ status });
  if (cursor) query.set("cursor", cursor);
  return apiJson(`/tasks?${query}`);
}

export function createTask(input: { title: string; status: TaskStatus }): Promise<Task> {
  return apiJson("/tasks", send("POST", input));
}

export function getTask(id: string): Promise<Task> {
  return apiJson(`/tasks/${id}`);
}

export function updateTask(id: string, input: TaskInput & { version: number }): Promise<Task> {
  return apiJson(`/tasks/${id}`, send("PUT", input));
}

export function moveTask(
  id: string,
  target: { status: TaskStatus; after_id: string | null },
): Promise<Task> {
  return apiJson(`/tasks/${id}/move`, send("POST", target));
}

export function deleteTask(id: string): Promise<void> {
  return apiJson(`/tasks/${id}`, { method: "DELETE" });
}
