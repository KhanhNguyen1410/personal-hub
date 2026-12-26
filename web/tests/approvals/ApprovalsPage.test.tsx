import { act, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { delay, HttpResponse, http } from "msw";
import { afterEach, expect, test, vi } from "vitest";
import { CORE, renderAt, serve } from "../helpers";
import { problem } from "../learning/support";
import { server } from "../setup";
import { APPROVALS_URL, approval, DECISION_URL } from "./support";

afterEach(() => {
  vi.useRealTimers();
});

function serveApprovals(items = [approval()]) {
  serve([CORE]);
  const state = { items, calls: [] as string[] };
  server.use(
    http.get(APPROVALS_URL, ({ request }) => {
      state.calls.push(new URL(request.url).searchParams.get("status") ?? "");
      return HttpResponse.json({ items: state.items, next_cursor: null });
    }),
    http.get(`${APPROVALS_URL}/:id`, () => HttpResponse.json(state.items[0])),
  );
  return state;
}

async function card() {
  return screen.findByRole("article", { name: "Dời 2 task quá hạn sang hôm nay" });
}

test("shows a pending approval with its details and both buttons", async () => {
  serveApprovals();
  renderAt("/hub/approvals");

  const item = await card();

  expect(within(item).getByText("Ôn SQL, Đọc docs")).toBeVisible();
  expect(within(item).getByText(/^Còn 1:59:/)).toBeVisible();
  expect(within(item).getByRole("button", { name: "Duyệt" })).toBeEnabled();
  expect(within(item).getByRole("button", { name: "Từ chối" })).toBeEnabled();
});

test("disables both buttons while a decision is in flight", async () => {
  const state = serveApprovals();
  server.use(
    http.post(DECISION_URL, async () => {
      await delay(200);
      state.items = [approval({ status: "approved", decided_via: "hub" })];
      return HttpResponse.json(state.items[0]);
    }),
  );
  renderAt("/hub/approvals");
  const item = await card();

  await userEvent.setup().click(within(item).getByRole("button", { name: "Duyệt" }));

  expect(within(item).getByRole("button", { name: "Duyệt" })).toBeDisabled();
  expect(within(item).getByRole("button", { name: "Từ chối" })).toBeDisabled();
  expect(await within(await card()).findByText("Đã duyệt qua Hub")).toBeVisible();
});

test("sends the decision the user chose", async () => {
  serveApprovals();
  const sent: unknown[] = [];
  server.use(
    http.post(DECISION_URL, async ({ request }) => {
      sent.push(await request.json());
      return HttpResponse.json(approval({ status: "rejected", decided_via: "hub" }));
    }),
  );
  renderAt("/hub/approvals");

  await userEvent.setup().click(within(await card()).getByRole("button", { name: "Từ chối" }));

  await vi.waitFor(() => expect(sent).toEqual([{ decision: "reject" }]));
});

test("shows 'already decided' instead of an error on 409", async () => {
  const state = serveApprovals();
  server.use(
    http.post(DECISION_URL, () => {
      state.items = [approval({ status: "approved", decided_via: "telegram" })];
      return problem("approval-already-decided", 409);
    }),
  );
  renderAt("/hub/approvals");

  await userEvent.setup().click(within(await card()).getByRole("button", { name: "Duyệt" }));

  expect(await screen.findByText("Đã được xử lý qua Telegram")).toBeVisible();
  expect(screen.queryByRole("alert")).toBeNull();
});

test("409 expired says it expired", async () => {
  const state = serveApprovals();
  server.use(
    http.post(DECISION_URL, () => {
      state.items = [approval({ status: "expired" })];
      return problem("approval-expired", 409);
    }),
  );
  renderAt("/hub/approvals");

  await userEvent.setup().click(within(await card()).getByRole("button", { name: "Duyệt" }));

  expect(await within(await card()).findByText("Đã hết hạn")).toBeVisible();
  expect(screen.queryByRole("alert")).toBeNull();
});

test("shows expired cards as expired without buttons", async () => {
  serveApprovals([
    approval({ status: "expired" }),
    approval({
      id: "00000000-0000-4000-8000-0000000000b2",
      title: "Quá hạn nhưng chưa đóng",
      expires_at: "2026-01-01T00:00:00Z",
    }),
  ]);
  renderAt("/hub/approvals");

  const expired = await card();
  const lapsed = await screen.findByRole("article", { name: "Quá hạn nhưng chưa đóng" });

  for (const item of [expired, lapsed]) {
    expect(within(item).getByText("Đã hết hạn")).toBeVisible();
    expect(within(item).queryByRole("button")).toBeNull();
  }
});

test("other failures show an error and keep the buttons", async () => {
  serveApprovals();
  server.use(http.post(DECISION_URL, () => problem("internal", 500)));
  renderAt("/hub/approvals");

  await userEvent.setup().click(within(await card()).getByRole("button", { name: "Duyệt" }));

  expect(await screen.findByRole("alert")).toHaveTextContent("Không gửi được quyết định");
  expect(within(await card()).getByRole("button", { name: "Duyệt" })).toBeEnabled();
});

test("empty list says there is nothing to approve", async () => {
  serveApprovals([]);
  renderAt("/hub/approvals");

  expect(await screen.findByText("Không có yêu cầu nào.")).toBeVisible();
});

test("polls pending approvals every 30 seconds", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const state = serveApprovals();
  renderAt("/hub/approvals");
  await card();
  const before = state.calls.filter((status) => status === "pending").length;

  await act(async () => {
    await vi.advanceTimersByTimeAsync(30_000);
  });

  const after = state.calls.filter((status) => status === "pending").length;
  expect(after).toBeGreaterThan(before);
});

test("menu shows how many approvals are pending", async () => {
  serveApprovals([approval(), approval({ id: "00000000-0000-4000-8000-0000000000b3" })]);
  renderAt("/hub/core");

  const link = await within(await screen.findByRole("navigation", { name: "Hub" })).findByRole(
    "link",
    { name: /Auto engine/ },
  );

  expect(await within(link).findByText("2 chờ")).toBeVisible();
});

test("the one who lost the race is never told that they approved it", async () => {
  const state = serveApprovals();
  server.use(
    http.post(DECISION_URL, () => {
      state.items = [approval({ status: "approved", decided_via: "hub" })];
      return problem("approval-already-decided", 409);
    }),
    http.get(`${APPROVALS_URL}/:id`, async () => {
      await delay(100);
      return HttpResponse.json(state.items[0]);
    }),
  );
  renderAt("/hub/approvals");
  const item = await card();
  const seen = new Set<string>();
  const watcher = new MutationObserver(() => seen.add(item.textContent ?? ""));
  watcher.observe(item, { childList: true, subtree: true, characterData: true });

  await userEvent.setup().click(within(item).getByRole("button", { name: "Duyệt" }));

  expect(await within(item).findByText("Đã được xử lý qua Hub")).toBeVisible();
  watcher.disconnect();
  expect([...seen].filter((text) => text.includes("Đã duyệt"))).toEqual([]);
});
