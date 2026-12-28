import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { delay, HttpResponse, http } from "msw";
import { afterEach, expect, test, vi } from "vitest";
import { CORE, LEARNING, renderAt, serve } from "../helpers";
import { server } from "../setup";
import { NOTES_URL, note, problem } from "./support";

const ID = "00000000-0000-4000-8000-0000000000c1";
const NOTE_URL = `${NOTES_URL}/${ID}`;

afterEach(() => {
  vi.restoreAllMocks();
});

async function fill(label: string, text: string) {
  const user = userEvent.setup();
  const box = await screen.findByLabelText(label);
  await user.click(box);
  await user.paste(text);
  return user;
}

function preview() {
  return screen.getByRole("region", { name: "Xem trước" });
}

function serveNewNote() {
  serve([CORE, LEARNING]);
  const posts: unknown[] = [];
  server.use(
    http.post(NOTES_URL, async ({ request }) => {
      const body = (await request.json()) as { title: string; body: string };
      posts.push(body);
      return HttpResponse.json(note({ id: ID, ...body }), { status: 201 });
    }),
    http.get(NOTE_URL, () => HttpResponse.json(note({ id: ID, title: "Ghi chú mới", body: "x" }))),
    http.get(NOTES_URL, () => HttpResponse.json({ items: [], next_cursor: null })),
  );
  return posts;
}

test("markdown preview renders headings, tables and code", async () => {
  serveNewNote();
  renderAt("/hub/learning/notes/new");

  await fill(
    "Nội dung",
    "# Tiêu đề lớn\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n```\nselect 1\n```\n",
  );

  const view = within(preview());
  expect(view.getByRole("heading", { level: 1, name: "Tiêu đề lớn" })).toBeVisible();
  expect(view.getByRole("table")).toBeVisible();
  expect(view.getByText("select 1").closest("pre")).not.toBeNull();
});

test("raw html and javascript links in a note do nothing", async () => {
  serveNewNote();
  renderAt("/hub/learning/notes/new");

  await fill(
    "Nội dung",
    '<img src=x onerror="alert(1)">\n\n[bấm](javascript:alert(1))\n\n[ok](https://a.dev)',
  );

  const view = within(preview());
  expect(preview().querySelector("img")).toBeNull();
  expect(view.getByText("bấm").closest("a")?.getAttribute("href") ?? "").not.toContain(
    "javascript:",
  );
  const link = view.getByRole("link", { name: "ok" });
  expect(link).toHaveAttribute("target", "_blank");
  expect(link).toHaveAttribute("rel", expect.stringContaining("noreferrer"));
});

test("leaving with unsaved text asks, after saving it does not", async () => {
  const posts = serveNewNote();
  const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
  const router = renderAt("/hub/learning/notes/new");
  const user = await fill("Tiêu đề", "Ghi chú mới");

  // WATCH: a blocked navigation never settles its promise, so do not await it.
  await act(async () => {
    void router.navigate({ to: "/learning/notes" as "/" });
  });
  await waitFor(() => expect(confirm).toHaveBeenCalledOnce());
  expect(router.state.location.pathname).toBe("/learning/notes/new");

  await user.click(screen.getByRole("button", { name: "Lưu" }));
  await waitFor(() => expect(router.state.location.pathname).toBe(`/learning/notes/${ID}`));
  expect(posts).toEqual([{ title: "Ghi chú mới", body: "" }]);

  confirm.mockClear();
  await act(async () => {
    await router.navigate({ to: "/learning/notes" as "/" });
  });
  expect(confirm).not.toHaveBeenCalled();
  expect(router.state.location.pathname).toBe("/learning/notes");
});

test("conflict keeps my text and offers the other version", async () => {
  serve([CORE, LEARNING]);
  const state = { current: note({ id: ID, title: "Gốc", body: "v1", version: 2 }) };
  server.use(
    http.get(NOTE_URL, () => HttpResponse.json(state.current)),
    http.put(NOTE_URL, () => problem("version-conflict", 409)),
  );
  renderAt(`/hub/learning/notes/${ID}/edit`);
  const body = await screen.findByLabelText("Nội dung");
  await waitFor(() => expect(body).toHaveValue("v1"));
  const user = userEvent.setup();
  await user.click(body);
  await user.paste(" của tôi");
  state.current = note({ id: ID, title: "Gốc", body: "bản ở tab khác", version: 3 });

  await user.click(screen.getByRole("button", { name: "Lưu" }));

  expect(await screen.findByRole("alert")).toHaveTextContent("Ghi chú đã được sửa ở nơi khác.");
  expect(body).toHaveValue("v1 của tôi");

  await user.click(screen.getByRole("button", { name: "Xem bản mới" }));

  await waitFor(() => expect(body).toHaveValue("bản ở tab khác"));
  expect(screen.queryByRole("alert")).toBeNull();
});

test("save sends the version that was loaded", async () => {
  serve([CORE, LEARNING]);
  const puts: unknown[] = [];
  server.use(
    http.get(NOTE_URL, () => HttpResponse.json(note({ id: ID, body: "a", version: 5 }))),
    http.put(NOTE_URL, async ({ request }) => {
      const body = (await request.json()) as { title: string; body: string };
      puts.push(body);
      return HttpResponse.json(note({ id: ID, ...body, version: 6 }));
    }),
  );
  renderAt(`/hub/learning/notes/${ID}/edit`);
  const body = await screen.findByLabelText("Nội dung");
  await waitFor(() => expect(body).toHaveValue("a"));
  const user = userEvent.setup();
  await user.click(body);
  await user.paste("b");

  await user.click(screen.getByRole("button", { name: "Lưu" }));

  await screen.findByText("Đã lưu");
  expect(puts).toEqual([{ title: "Ghi chú SQL", body: "ab", version: 5 }]);
});

test("delete asks first, then returns to the list", async () => {
  serve([CORE, LEARNING]);
  let deletes = 0;
  server.use(
    http.get(NOTE_URL, () => HttpResponse.json(note({ id: ID }))),
    http.get(NOTES_URL, () => HttpResponse.json({ items: [], next_cursor: null })),
    http.delete(NOTE_URL, () => {
      deletes += 1;
      return new HttpResponse(null, { status: 204 });
    }),
  );
  const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
  const router = renderAt(`/hub/learning/notes/${ID}/edit`);
  await screen.findByDisplayValue("Ghi chú SQL");
  const user = userEvent.setup();

  await user.click(screen.getByRole("button", { name: "Xoá" }));
  expect(deletes).toBe(0);

  confirm.mockReturnValue(true);
  await user.click(screen.getByRole("button", { name: "Xoá" }));

  await waitFor(() => expect(router.state.location.pathname).toBe("/learning/notes"));
  expect(deletes).toBe(1);
});

test("an unknown note says so", async () => {
  serve([CORE, LEARNING]);
  server.use(http.get(NOTE_URL, () => problem("not-found", 404)));
  renderAt(`/hub/learning/notes/${ID}/edit`);

  expect(await screen.findByRole("alert")).toHaveTextContent("Không tìm thấy ghi chú.");
});

test("a double click on save creates one note", async () => {
  serve([CORE, LEARNING]);
  let posts = 0;
  server.use(
    http.post(NOTES_URL, async ({ request }) => {
      posts += 1;
      await delay(150);
      const body = (await request.json()) as { title: string; body: string };
      return HttpResponse.json(note({ id: ID, ...body }), { status: 201 });
    }),
    http.get(NOTE_URL, () => HttpResponse.json(note({ id: ID, title: "T", body: "x" }))),
    http.get(NOTES_URL, () => HttpResponse.json({ items: [], next_cursor: null })),
  );
  const router = renderAt("/hub/learning/notes/new");
  const user = await fill("Tiêu đề", "T");
  const save = screen.getByRole("button", { name: "Lưu" });

  await user.dblClick(save);

  // A new note, once saved, is shown for reading.
  await waitFor(() => expect(router.state.location.pathname).toBe(`/learning/notes/${ID}`));
  expect(posts).toBe(1);
});

test("showing the latest version tells me when it cannot be loaded", async () => {
  serve([CORE, LEARNING]);
  let reads = 0;
  server.use(
    http.get(NOTE_URL, () => {
      reads += 1;
      return reads === 1
        ? HttpResponse.json(note({ id: ID, body: "v1", version: 2 }))
        : problem("not-found", 404);
    }),
    http.put(NOTE_URL, () => problem("version-conflict", 409)),
  );
  renderAt(`/hub/learning/notes/${ID}/edit`);
  const body = await screen.findByLabelText("Nội dung");
  await waitFor(() => expect(body).toHaveValue("v1"));
  const user = userEvent.setup();
  await user.click(body);
  await user.paste("!");
  await user.click(screen.getByRole("button", { name: "Lưu" }));
  await user.click(await screen.findByRole("button", { name: "Xem bản mới" }));

  expect(await screen.findByRole("alert")).not.toHaveTextContent("đã được sửa ở nơi khác");
  expect(body).toHaveValue("v1!");
});

/** The gateway stops answering, and the browser comes back to this tab. */
async function returnToDeadService() {
  let asked = 0;
  server.use(
    http.get(NOTE_URL, () => {
      asked += 1;
      return problem("upstream", 502);
    }),
  );
  act(() => {
    window.dispatchEvent(new Event("visibilitychange"));
  });
  await waitFor(() => expect(asked).toBe(1));
  await act(() => delay(50));
}

test("a reload that fails in the background does not throw away what I am typing", async () => {
  serveNewNote();
  renderAt(`/hub/learning/notes/${ID}/edit`);
  await fill("Nội dung", " và phần vừa gõ");

  await returnToDeadService();

  expect(screen.getByLabelText("Nội dung")).toHaveValue("x và phần vừa gõ");
});

test("a reload that fails in the background leaves the note I am reading", async () => {
  serveNewNote();
  renderAt(`/hub/learning/notes/${ID}`);
  await screen.findByRole("article", { name: "Ghi chú mới" });

  await returnToDeadService();

  expect(screen.getByRole("article", { name: "Ghi chú mới" })).toBeVisible();
  expect(screen.getByRole("alert")).toHaveTextContent(/có thể đã cũ/);
});

test("an address that climbs out of the notes reaches no other resource", async () => {
  serve([CORE, LEARNING]);
  const reached: string[] = [];
  server.use(
    http.all("*/api/learning/v1/tasks/:id", ({ request }) => {
      reached.push(request.method);
      return HttpResponse.json(note());
    }),
  );
  renderAt(`/hub/learning/notes/..%2Ftasks%2F${ID}/edit`);

  expect(await screen.findByText("Không tìm thấy ghi chú.")).toBeVisible();
  expect(reached).toEqual([]);
});
