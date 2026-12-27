import { HttpResponse, http } from "msw";
import type { Document, Note, Page, Task, TaskStatus } from "../../src/modules/learning/api";
import { CORE, LEARNING, serve } from "../helpers";
import { server } from "../setup";

export function task(overrides: Partial<Task> = {}): Task {
  return {
    id: "00000000-0000-4000-8000-000000000001",
    title: "Học SQL",
    description: "",
    status: "todo",
    due_date: null,
    version: 1,
    created_at: "2026-12-19T09:00:00Z",
    updated_at: "2026-12-19T09:00:00Z",
    ...overrides,
  };
}

export function problem(slug: string, status: number, detail = "x") {
  return HttpResponse.json(
    { type: `urn:hub:problem:${slug}`, title: slug, status, detail },
    { status, headers: { "Content-Type": "application/problem+json" } },
  );
}

export const TASKS_URL = "*/api/learning/v1/tasks";

export type Columns = Partial<Record<TaskStatus, Page<Task>>>;

/** A logged-in Hub whose `learning` service answers `columns` page by page. */
export function serveBoard(columns: Columns) {
  serve([CORE, LEARNING]);
  const calls: string[] = [];
  server.use(
    http.get(TASKS_URL, ({ request }) => {
      const url = new URL(request.url);
      const status = url.searchParams.get("status") as TaskStatus;
      calls.push(`${status}:${url.searchParams.get("cursor") ?? ""}`);
      return HttpResponse.json(columns[status] ?? { items: [], next_cursor: null });
    }),
  );
  return calls;
}

export function note(overrides: Partial<Note> = {}): Note {
  return {
    id: "00000000-0000-4000-8000-0000000000c1",
    title: "Ghi chú SQL",
    body: "",
    version: 1,
    created_at: "2026-12-19T09:00:00Z",
    updated_at: "2026-12-19T09:00:00Z",
    ...overrides,
  };
}

export function doc(overrides: Partial<Document> = {}): Document {
  return {
    id: "00000000-0000-4000-8000-0000000000d1",
    name: "bao-cao.pdf",
    content_type: "application/octet-stream",
    size_bytes: 2048,
    sha256: "0".repeat(64),
    created_at: "2026-12-19T09:00:00Z",
    ...overrides,
  };
}

export const NOTES_URL = "*/api/learning/v1/notes";
export const DOCUMENTS_URL = "*/api/learning/v1/documents";
