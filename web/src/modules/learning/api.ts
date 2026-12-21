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

export interface Note extends NoteSummary {
  body: string;
}

export interface NoteSummary {
  id: string;
  title: string;
  version: number;
  created_at: string;
  updated_at: string;
}

export interface NoteInput {
  title: string;
  body: string;
}

export interface Document {
  id: string;
  name: string;
  content_type: string;
  size_bytes: number;
  sha256: string;
  created_at: string;
}

/** Same ceiling as the service: refusing here saves a 20 MiB upload that would be rejected anyway. */
export const MAX_UPLOAD_BYTES = 20 * 1024 * 1024;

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

function pageOf(path: string, cursor: string | null): string {
  return cursor ? `${path}?${new URLSearchParams({ cursor })}` : path;
}

export function listNotes(cursor: string | null = null): Promise<Page<NoteSummary>> {
  return apiJson(pageOf("/notes", cursor));
}

export function getNote(id: string): Promise<Note> {
  return apiJson(`/notes/${id}`);
}

export function createNote(input: NoteInput): Promise<Note> {
  return apiJson("/notes", send("POST", input));
}

export function updateNote(id: string, input: NoteInput & { version: number }): Promise<Note> {
  return apiJson(`/notes/${id}`, send("PUT", input));
}

export function deleteNote(id: string): Promise<void> {
  return apiJson(`/notes/${id}`, { method: "DELETE" });
}

export function listDocuments(cursor: string | null = null): Promise<Page<Document>> {
  return apiJson(pageOf("/documents", cursor));
}

/** The body is the raw file (not multipart): the service streams it to disk without parsing a form. */
export async function uploadDocument(file: File): Promise<Document> {
  const response = await apiFetch(`${BASE}/documents?name=${encodeURIComponent(file.name)}`, {
    method: "POST",
    body: file,
    headers: { "Content-Type": "application/octet-stream" },
  });
  return (await response.json()) as Document;
}

export function renameDocument(id: string, name: string): Promise<Document> {
  return apiJson(`/documents/${id}`, send("PUT", { name }));
}

export function deleteDocument(id: string): Promise<void> {
  return apiJson(`/documents/${id}`, { method: "DELETE" });
}

const REVOKE_DELAY_MS = 1000;

// LEARN: không dùng `<a href>` thẳng tới /content: access token chỉ nằm trong bộ nhớ, trình duyệt
// không tự gắn header Authorization. Nên tải blob qua `apiFetch` rồi cho trình duyệt "lưu" blob đó.
// WATCH: `Content-Disposition` từ server chỉ có `filename="document"`; tên thật lấy từ `doc.name`.
export async function downloadDocument(doc: Document): Promise<void> {
  const response = await apiFetch(`${BASE}/documents/${doc.id}/content`);
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = doc.name;
  // WATCH: gắn vào DOM rồi mới click, và chỉ thu hồi URL sau một lúc: Firefox/Safari bắt đầu tải
  // bất đồng bộ, thu hồi ngay thì file rỗng hoặc tải hỏng.
  document.body.append(link);
  try {
    link.click();
  } finally {
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), REVOKE_DELAY_MS);
  }
}
