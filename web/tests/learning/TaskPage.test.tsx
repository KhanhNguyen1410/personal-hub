import { act, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { delay, HttpResponse, http } from "msw";
import { afterEach, expect, test, vi } from "vitest";
import { CORE, LEARNING, renderAt, serve } from "../helpers";
import { server } from "../setup";
import { problem, task } from "./support";

const ID = "00000000-0000-4000-8000-0000000000aa";
const URL_OF_TASK = `*/api/learning/v1/tasks/${ID}`;

afterEach(() => {
  vi.restoreAllMocks();
});

function serveTask(
  initial = task({ id: ID, title: "Học SQL", version: 3, due_date: "2026-12-31" }),
) {
  serve([CORE, LEARNING]);
  const state = { current: initial, puts: [] as unknown[], deletes: 0 };
  server.use(
    http.get(URL_OF_TASK, () => HttpResponse.json(state.current)),
    http.get("*/api/learning/v1/tasks", () => HttpResponse.json({ items: [], next_cursor: null })),
    http.delete(URL_OF_TASK, () => {
      state.deletes += 1;
      return new HttpResponse(null, { status: 204 });
    }),
  );
  return state;
}

async function titleBox() {
  const box = await screen.findByLabelText("Tiêu đề");
  await waitFor(() => expect(box).not.toHaveValue(""));
  return box;
}

test("shows the task in a form", async () => {
  serveTask();
  renderAt(`/hub/learning/tasks/${ID}`);

  expect(await titleBox()).toHaveValue("Học SQL");
  expect(screen.getByLabelText("Hạn")).toHaveValue("2026-12-31");
});

test("save sends the version that was loaded", async () => {
  const state = serveTask();
  server.use(
    http.put(URL_OF_TASK, async ({ request }) => {
      const body = (await request.json()) as { title: string; version: number };
      state.puts.push(body);
      return HttpResponse.json({ ...state.current, title: body.title, version: 4 });
    }),
  );
  renderAt(`/hub/learning/tasks/${ID}`);
  const user = userEvent.setup();

  const box = await titleBox();
  await user.clear(box);
  await user.type(box, "Học Postgres");
  await user.click(screen.getByRole("button", { name: "Lưu" }));

  await screen.findByText("Đã lưu");
  expect(state.puts).toEqual([
    { title: "Học Postgres", description: "", due_date: "2026-12-31", version: 3 },
  ]);
});

test("clearing the date sends null", async () => {
  const state = serveTask();
  server.use(
    http.put(URL_OF_TASK, async ({ request }) => {
      state.puts.push(await request.json());
      return HttpResponse.json({ ...state.current, due_date: null, version: 4 });
    }),
  );
  renderAt(`/hub/learning/tasks/${ID}`);
  const user = userEvent.setup();

  await titleBox();
  await user.clear(screen.getByLabelText("Hạn"));
  await user.click(screen.getByRole("button", { name: "Lưu" }));

  await screen.findByText("Đã lưu");
  expect(state.puts[0]).toMatchObject({ due_date: null });
});

test("conflict keeps what I typed and offers the new version", async () => {
  const state = serveTask();
  server.use(http.put(URL_OF_TASK, () => problem("version-conflict", 409)));
  renderAt(`/hub/learning/tasks/${ID}`);
  const user = userEvent.setup();
  const box = await titleBox();
  await user.clear(box);
  await user.type(box, "bản của tôi");
  state.current = task({ id: ID, title: "bản ở tab khác", version: 4 });

  await user.click(screen.getByRole("button", { name: "Lưu" }));

  expect(await screen.findByRole("alert")).toHaveTextContent("Việc đã được sửa ở nơi khác.");
  expect(box).toHaveValue("bản của tôi");

  await user.click(screen.getByRole("button", { name: "Xem bản mới" }));

  await waitFor(() => expect(box).toHaveValue("bản ở tab khác"));
  expect(screen.queryByRole("alert")).toBeNull();
});

test("delete asks first", async () => {
  const state = serveTask();
  const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
  const router = renderAt(`/hub/learning/tasks/${ID}`);
  const user = userEvent.setup();
  await titleBox();

  await user.click(screen.getByRole("button", { name: "Xoá" }));

  expect(confirm).toHaveBeenCalledOnce();
  expect(state.deletes).toBe(0);
  expect(router.state.location.pathname).toBe(`/learning/tasks/${ID}`);

  confirm.mockReturnValue(true);
  await user.click(screen.getByRole("button", { name: "Xoá" }));

  await waitFor(() => expect(router.state.location.pathname).toBe("/learning/tasks"));
  expect(state.deletes).toBe(1);
});

test("missing scope tells me to log in again", async () => {
  serveTask();
  server.use(http.put(URL_OF_TASK, () => problem("insufficient-scope", 403)));
  renderAt(`/hub/learning/tasks/${ID}`);
  await titleBox();

  await userEvent.setup().click(screen.getByRole("button", { name: "Lưu" }));

  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Tài khoản chưa có quyền, hãy đăng nhập lại.",
  );
});

test("an unknown task says so", async () => {
  serve([CORE, LEARNING]);
  server.use(http.get(URL_OF_TASK, () => problem("not-found", 404)));
  renderAt(`/hub/learning/tasks/${ID}`);

  expect(await screen.findByRole("alert")).toHaveTextContent("Không tìm thấy việc này.");
});

test("moving from one task to another shows the other task, not the old form", async () => {
  const OTHER = "00000000-0000-4000-8000-0000000000bb";
  serveTask();
  server.use(
    http.get(`*/api/learning/v1/tasks/${OTHER}`, () =>
      HttpResponse.json(task({ id: OTHER, title: "Việc khác", version: 9 })),
    ),
  );
  const router = renderAt(`/hub/learning/tasks/${ID}`);
  expect(await titleBox()).toHaveValue("Học SQL");

  await act(async () => {
    await router.navigate({ to: `/learning/tasks/${OTHER}` as "/" });
  });

  await waitFor(() => expect(screen.getByLabelText("Tiêu đề")).toHaveValue("Việc khác"));
});

test("a double click on save sends one update", async () => {
  const state = serveTask();
  server.use(
    http.put(URL_OF_TASK, async ({ request }) => {
      const body = (await request.json()) as { title: string; version: number };
      state.puts.push(body);
      await delay(150);
      return HttpResponse.json({ ...state.current, title: body.title, version: 4 });
    }),
  );
  renderAt(`/hub/learning/tasks/${ID}`);
  const user = userEvent.setup();
  const box = await titleBox();
  await user.clear(box);
  await user.type(box, "Học Postgres");

  await user.dblClick(screen.getByRole("button", { name: "Lưu" }));

  await screen.findByText("Đã lưu");
  expect(state.puts).toHaveLength(1);
});

test("showing the latest version tells me when it cannot be loaded", async () => {
  const state = serveTask();
  server.use(http.put(URL_OF_TASK, () => problem("version-conflict", 409)));
  renderAt(`/hub/learning/tasks/${ID}`);
  const user = userEvent.setup();
  const box = await titleBox();
  await user.type(box, "!");
  await user.click(screen.getByRole("button", { name: "Lưu" }));
  await screen.findByRole("button", { name: "Xem bản mới" });
  server.use(http.get(URL_OF_TASK, () => problem("not-found", 404)));
  state.current = task({ id: ID, version: 9 });

  await user.click(screen.getByRole("button", { name: "Xem bản mới" }));

  await waitFor(() =>
    expect(screen.getByRole("alert")).not.toHaveTextContent("đã được sửa ở nơi khác"),
  );
  expect(box).toHaveValue("Học SQL!");
});

test("a reload that fails in the background leaves the form as I typed it", async () => {
  serveTask();
  renderAt(`/hub/learning/tasks/${ID}`);
  await userEvent.setup().type(await titleBox(), " nâng cao");
  let refused = 0;
  server.use(
    http.get(URL_OF_TASK, () => {
      refused += 1;
      return problem("upstream", 502);
    }),
  );

  act(() => {
    window.dispatchEvent(new Event("visibilitychange"));
  });
  await waitFor(() => expect(refused).toBe(1));
  await act(() => delay(50));

  expect(screen.getByLabelText("Tiêu đề")).toHaveValue("Học SQL nâng cao");
});
