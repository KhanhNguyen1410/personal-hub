import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { HttpResponse, http } from "msw";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { Approval } from "../src/hub/approvals/api";
import { vietnamDay } from "../src/hub/time";
import type { Task, TaskStatus } from "../src/modules/learning/api";
import { APPROVALS_URL, approval, press } from "./approvals/support";
import { CORE, DEMO, LEARNING, renderAt, serve } from "./helpers";
import { problem, TASKS_URL, task } from "./learning/support";
import { server } from "./setup";
import { ACCOUNT_URL, account, position, TRADING } from "./trading/support";

const TODAY = vietnamDay(new Date());
const MOVE_URL = `${TASKS_URL}/:id/move`;
const HOUR_MS = 3_600_000;
const inHours = (hours: number) => new Date(Date.now() + hours * HOUR_MS).toISOString();

/** A learning service that remembers its tasks and answers one task a page. */
function serveTasks(tasks: Task[]) {
  const state = { tasks, moves: [] as { id: string; status: TaskStatus; after_id: unknown }[] };
  server.use(
    http.get(TASKS_URL, ({ request }) => {
      const params = new URL(request.url).searchParams;
      const column = state.tasks.filter((item) => item.status === params.get("status"));
      const at = Number(params.get("cursor") ?? 0);
      const next = at + 1 < column.length ? String(at + 1) : null;
      return HttpResponse.json({ items: column.slice(at, at + 1), next_cursor: next });
    }),
    http.post(MOVE_URL, async ({ request, params }) => {
      const target = (await request.json()) as { status: TaskStatus; after_id: string | null };
      const id = String(params.id);
      state.moves.push({ id, ...target });
      state.tasks = state.tasks.map((item) =>
        item.id === id ? { ...item, status: target.status } : item,
      );
      return HttpResponse.json(state.tasks.find((item) => item.id === id));
    }),
  );
  return state;
}

function serveApprovals(items: Approval[]) {
  const state = { items };
  server.use(
    http.get(APPROVALS_URL, () => HttpResponse.json({ items: state.items, next_cursor: null })),
    http.get(`${APPROVALS_URL}/:id`, ({ params }) =>
      HttpResponse.json(state.items.find((item) => item.id === params.id)),
    ),
    http.post(`${APPROVALS_URL}/:id/decision`, ({ params }) => {
      const chosen = state.items.find((item) => item.id === params.id) as Approval;
      state.items = state.items.filter((item) => item !== chosen);
      return HttpResponse.json({ ...chosen, status: "approved", decided_via: "hub" });
    }),
  );
  return state;
}

const section = (name: string) => screen.findByRole("region", { name });

afterEach(() => {
  vi.useRealTimers();
});

beforeEach(() => {
  serve([CORE, LEARNING, TRADING]);
});

test("today lists what is due, the overdue first, from every page of both columns", async () => {
  serveTasks([
    task({ id: "a", title: "Không hạn" }),
    task({ id: "b", title: "Hạn hôm nay", due_date: TODAY }),
    task({ id: "c", title: "Hạn xa", due_date: "2999-01-01" }),
    task({ id: "d", title: "Quá hạn", due_date: "2026-01-02", status: "doing" }),
    task({ id: "e", title: "Đã xong", due_date: TODAY, status: "done" }),
  ]);
  renderAt("/hub/core");

  await screen.findByText("Còn 2 việc");
  const today = await section("Việc hôm nay");
  const titles = (await within(today).findAllByRole("link")).map((link) => link.textContent);

  expect(titles).toEqual(["Quá hạn", "Hạn hôm nay"]);
  expect(within(today).getByText(/^Quá hạn từ 02\/01/)).toBeVisible();
});

test("pressing the circle finishes a task, pressing again puts it back where it was", async () => {
  const state = serveTasks([
    task({ id: "a", title: "Đứng trước", status: "doing" }),
    task({ id: "b", title: "Ôn SQL", due_date: TODAY, status: "doing" }),
  ]);
  renderAt("/hub/core");
  const user = userEvent.setup();
  const circle = await screen.findByRole("button", { name: "Xong: Ôn SQL" });
  expect(circle).toHaveAttribute("aria-pressed", "false");

  await user.click(circle);
  await waitFor(() => expect(state.moves).toHaveLength(1));
  expect(await screen.findByText("Xong hết rồi")).toBeVisible();
  // The task is gone from the open ones, but stays on the page so that it can be undone.
  expect(await screen.findByText("1 việc đang làm")).toBeVisible();
  const pressed = screen.getByRole("button", { name: "Xong: Ôn SQL" });
  expect(pressed).toHaveAttribute("aria-pressed", "true");

  await user.click(pressed);
  await waitFor(() => expect(state.moves).toHaveLength(2));

  expect(state.moves).toEqual([
    { id: "b", status: "done", after_id: null },
    { id: "b", status: "doing", after_id: "a" },
  ]);
  expect(await screen.findByRole("button", { name: "Xong: Ôn SQL" })).toHaveAttribute(
    "aria-pressed",
    "false",
  );
});

test("a task that could not be finished goes back to open, and the page says so", async () => {
  serveTasks([task({ id: "b", title: "Ôn SQL", due_date: TODAY })]);
  server.use(http.post(MOVE_URL, () => problem("boom", 500)));
  renderAt("/hub/core");

  await userEvent.setup().click(await screen.findByRole("button", { name: "Xong: Ôn SQL" }));

  expect(await screen.findByRole("alert")).toHaveTextContent("Không lưu được");
  expect(screen.getByRole("button", { name: "Xong: Ôn SQL" })).toHaveAttribute(
    "aria-pressed",
    "false",
  );
});

test("a dead learning service leaves the decision usable", async () => {
  serveApprovals([approval()]);
  server.use(http.get(TASKS_URL, () => problem("upstream", 502)));
  renderAt("/hub/core");

  expect(await within(await section("Việc hôm nay")).findByRole("alert")).toBeVisible();
  const decision = await section("Cần bạn quyết định");
  await press("Duyệt", decision);

  expect(await within(decision).findByText("Đã duyệt qua Hub")).toBeVisible();
});

test("shows the request that expires first and how many others wait", async () => {
  serveApprovals([
    approval({ id: "late", title: "Còn lâu", expires_at: inHours(5) }),
    approval({ id: "soon", title: "Sắp hết hạn", expires_at: inHours(1) }),
    approval({ id: "past", title: "Đã quá hạn", expires_at: inHours(-1) }),
  ]);
  renderAt("/hub/core");

  const decision = await section("Cần bạn quyết định");

  expect(await within(decision).findByRole("article", { name: "Sắp hết hạn" })).toBeVisible();
  expect(within(decision).getAllByRole("article")).toHaveLength(1);
  expect(within(decision).getByRole("link", { name: "Còn 1 yêu cầu khác" })).toHaveAttribute(
    "href",
    "/hub/engine",
  );
});

test("the next request comes only when asked, so a second press cannot approve it", async () => {
  serveApprovals([
    approval({ id: "one", title: "Yêu cầu một", expires_at: inHours(1) }),
    approval({ id: "two", title: "Yêu cầu hai", expires_at: inHours(2) }),
  ]);
  renderAt("/hub/core");
  const user = userEvent.setup();
  const decision = await section("Cần bạn quyết định");

  await press("Duyệt", decision);
  expect(await within(decision).findByText("Đã duyệt qua Hub")).toBeVisible();
  expect(within(decision).queryByRole("button", { name: "Duyệt" })).not.toBeInTheDocument();

  await user.click(await within(decision).findByRole("button", { name: "Xem yêu cầu tiếp theo" }));

  const second = within(decision).getByRole("article", { name: "Yêu cầu hai" });
  expect(second).toBeVisible();
  // The other half of a double click lands on what has taken the place of the button.
  await user.click(within(second).getByRole("button", { name: "Duyệt" }));
  expect(within(second).getByRole("button", { name: "Duyệt" })).toBeEnabled();
});

test("nothing to do and nothing to decide are said in words", async () => {
  renderAt("/hub/core");

  expect(await screen.findByText("Không có việc nào tới hạn.")).toBeVisible();
  expect(await screen.findByText("Không có gì chờ bạn quyết định.")).toBeVisible();
});

test("a tile for every service, with the number its module gives", async () => {
  serve([CORE, LEARNING, TRADING, { ...DEMO, status: "unavailable" }]);
  serveTasks([task({ id: "a", status: "doing" }), task({ id: "b", status: "doing" })]);
  serveApprovals([approval()]);
  server.use(http.get(ACCOUNT_URL, () => HttpResponse.json(account({ positions: [position()] }))));
  renderAt("/hub/core");

  const services = await section("Dịch vụ");

  expect(
    await within(services).findByRole("link", { name: /Learning.*2 việc đang làm/ }),
  ).toHaveAttribute("href", "/hub/learning/tasks");
  expect(
    await within(services).findByRole("link", { name: /Trading.*1 vị thế giả lập đang mở/ }),
  ).toBeVisible();
  expect(
    await within(services).findByRole("link", { name: /Auto engine.*1 chờ duyệt/ }),
  ).toBeVisible();
  // A dead service is shown, but leads nowhere.
  expect(within(services).getByText("Demo")).toBeVisible();
  expect(within(services).queryByRole("link", { name: /Demo/ })).not.toBeInTheDocument();
  expect(within(services).queryByText("Tổng quan")).not.toBeInTheDocument();
});

test("when the services stop answering, old numbers are marked and nothing is called empty", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  serveTasks([task({ id: "a", title: "Ôn SQL", due_date: TODAY, status: "doing" })]);
  renderAt("/hub/core");
  await screen.findByText("Không có gì chờ bạn quyết định.");
  await screen.findByText("1 việc đang làm");
  await screen.findByText("0 vị thế giả lập đang mở");
  for (const url of [TASKS_URL, APPROVALS_URL, ACCOUNT_URL]) {
    server.use(http.get(url, () => problem("upstream", 502)));
  }

  await act(async () => {
    await vi.advanceTimersByTimeAsync(31_000);
    window.dispatchEvent(new Event("visibilitychange"));
    await vi.advanceTimersByTimeAsync(1_000);
  });

  expect(await screen.findByText("1 việc đang làm, có thể đã cũ")).toBeVisible();
  expect(await screen.findByText("0 vị thế giả lập đang mở, có thể đã cũ")).toBeVisible();
  expect(await screen.findByText("Không có gì chờ duyệt, có thể đã cũ")).toBeVisible();
  expect(screen.queryByText("Không có gì chờ bạn quyết định.")).toBeNull();
  for (const name of ["Cần bạn quyết định", "Việc hôm nay"]) {
    expect(within(await section(name)).getByRole("alert")).toHaveTextContent(/có thể đã cũ/);
  }
});
