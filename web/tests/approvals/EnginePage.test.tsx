import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { delay, HttpResponse, http } from "msw";
import { afterEach, expect, test, vi } from "vitest";
import { CORE, renderAt, serve } from "../helpers";
import { problem } from "../learning/support";
import { server } from "../setup";
import { APPROVAL_ID, APPROVALS_URL, approval, DECISION_URL, press } from "./support";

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

const OTHER_ID = "00000000-0000-4000-8000-0000000000b2";
const THIRD_ID = "00000000-0000-4000-8000-0000000000b4";
const inHours = (hours: number) => new Date(Date.now() + hours * 3600_000).toISOString();

async function list() {
  return screen.findByRole("navigation", { name: "Danh sách yêu cầu" });
}

/** The titles in the list, top to bottom, and the one that is open. */
async function rows() {
  const links = await within(await list()).findAllByRole("link");
  const title = (link: HTMLElement) => link.querySelector(".request-list__title")?.textContent;
  return {
    titles: links.map(title),
    current: links.filter((link) => link.hasAttribute("aria-current")).map(title),
  };
}

async function card() {
  return screen.findByRole("article", { name: "Dời 2 task quá hạn sang hôm nay" });
}

test("shows a pending approval with its details and both buttons", async () => {
  serveApprovals();
  renderAt("/hub/engine");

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
  renderAt("/hub/engine");
  const item = await card();

  await press("Duyệt", item);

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
  renderAt("/hub/engine");

  await press("Từ chối", await card());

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
  renderAt("/hub/engine");

  await press("Duyệt", await card());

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
  renderAt("/hub/engine");

  await press("Duyệt", await card());

  expect(await within(await card()).findByText("Đã hết hạn")).toBeVisible();
  expect(screen.queryByRole("alert")).toBeNull();
});

test("a request past its deadline is expired, closed by the server or not", async () => {
  serveApprovals([
    approval({ status: "expired" }),
    approval({
      id: OTHER_ID,
      title: "Quá hạn nhưng chưa đóng",
      expires_at: "2026-01-01T00:00:00Z",
    }),
  ]);
  renderAt("/hub/engine");

  const rows = await list();
  expect(within(rows).getAllByText("Đã hết hạn")).toHaveLength(2);
  for (const title of ["Dời 2 task quá hạn sang hôm nay", "Quá hạn nhưng chưa đóng"]) {
    await userEvent.setup().click(within(rows).getByRole("link", { name: new RegExp(title) }));
    const item = await screen.findByRole("article", { name: title });
    expect(within(item).getByText("Đã hết hạn")).toBeVisible();
    expect(within(item).queryByRole("button")).toBeNull();
  }
});

test("other failures show an error and keep the buttons", async () => {
  serveApprovals();
  server.use(http.post(DECISION_URL, () => problem("internal", 500)));
  renderAt("/hub/engine");

  await press("Duyệt", await card());

  expect(await screen.findByRole("alert")).toHaveTextContent("Không gửi được quyết định");
  expect(within(await card()).getByRole("button", { name: "Duyệt" })).toBeEnabled();
});

test("empty list says there is nothing to approve", async () => {
  serveApprovals([]);
  renderAt("/hub/engine");

  expect(await screen.findByText("Không có yêu cầu nào.")).toBeVisible();
});

test("polls pending approvals every 30 seconds", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const state = serveApprovals();
  renderAt("/hub/engine");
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
  renderAt("/hub/engine");
  const item = await card();
  const seen = new Set<string>();
  const watcher = new MutationObserver(() => seen.add(item.textContent ?? ""));
  watcher.observe(item, { childList: true, subtree: true, characterData: true });

  await press("Duyệt", item);

  expect(await within(item).findByText("Đã được xử lý qua Hub")).toBeVisible();
  watcher.disconnect();
  expect([...seen].filter((text) => text.includes("Đã duyệt"))).toEqual([]);
});

test("an old link to /approvals opens the new page, on the same request", async () => {
  serveApprovals([approval(), approval({ id: OTHER_ID, title: "Yêu cầu khác" })]);
  const router = renderAt(`/hub/approvals?approval=${OTHER_ID}`);

  expect(await screen.findByRole("article", { name: "Yêu cầu khác" })).toBeVisible();
  expect(router.state.location.pathname).toBe("/engine");
});

test("what waits comes first, the nearest deadline on top, then the rest as the API gives them", async () => {
  serveApprovals([
    approval({ id: OTHER_ID, title: "Đã xong", status: "approved", decided_via: "hub" }),
    approval({ id: THIRD_ID, title: "Còn lâu", expires_at: inHours(5) }),
    approval({ title: "Sắp hết hạn", expires_at: inHours(1) }),
  ]);
  renderAt("/hub/engine");

  expect(await rows()).toEqual({
    titles: ["Sắp hết hạn", "Còn lâu", "Đã xong"],
    current: ["Sắp hết hạn"],
  });
  expect(screen.getAllByRole("article")).toHaveLength(1);
});

test("every state in the list is written, not only drawn", async () => {
  serveApprovals([
    approval(),
    approval({ id: OTHER_ID, status: "approved", decided_via: "hub" }),
    approval({ id: THIRD_ID, status: "rejected", decided_via: "hub" }),
  ]);
  renderAt("/hub/engine");

  const shown = await list();
  for (const state of ["Chờ bạn duyệt", "Đã duyệt", "Đã từ chối"]) {
    expect(await within(shown).findByText(state)).toBeVisible();
  }
});

test("the address names the open request, and Auto engine stays marked in the menu", async () => {
  serveApprovals([approval(), approval({ id: OTHER_ID, title: "Yêu cầu khác" })]);
  const router = renderAt("/hub/engine");

  await userEvent
    .setup()
    .click(await within(await list()).findByRole("link", { name: /Yêu cầu khác/ }));

  expect(await screen.findByRole("article", { name: "Yêu cầu khác" })).toBeVisible();
  expect(router.state.location.search).toEqual({ approval: OTHER_ID });
  expect((await rows()).current).toEqual(["Yêu cầu khác"]);
  const menu = screen.getByRole("navigation", { name: "Hub" });
  expect(within(menu).getByRole("link", { name: /Auto engine/ })).toHaveAttribute(
    "aria-current",
    "page",
  );
});

test("a request newer than the list is asked for by its id", async () => {
  serveApprovals([approval({ id: OTHER_ID, title: "Yêu cầu cũ" })]);
  server.use(http.get(`${APPROVALS_URL}/${APPROVAL_ID}`, () => HttpResponse.json(approval())));
  renderAt(`/hub/engine?approval=${APPROVAL_ID}`);

  expect(await card()).toBeVisible();
  expect(screen.queryByText(/Không mở được/)).toBeNull();
  expect((await rows()).titles).toHaveLength(2);
});

test.each([OTHER_ID, "khong-phai-id", "123", "."])(
  "an unknown id (%s) opens the first request and says so",
  async (id) => {
    serveApprovals();
    server.use(
      http.get(`${APPROVALS_URL}/${OTHER_ID}`, () => problem("approval-not-found", 404)),
      http.get(`${APPROVALS_URL}/`, () => HttpResponse.json({ items: [], next_cursor: null })),
    );
    renderAt(`/hub/engine?approval=${id}`);

    expect(await screen.findByText(/Không mở được yêu cầu trong liên kết/)).toBeVisible();
    expect(await card()).toBeVisible();
  },
);

test("the open request stays after a decision, so a second press cannot approve the next", async () => {
  const state = serveApprovals([
    approval({ title: "Yêu cầu một", expires_at: inHours(1) }),
    approval({ id: OTHER_ID, title: "Yêu cầu hai", expires_at: inHours(2) }),
  ]);
  server.use(
    http.post(DECISION_URL, () => {
      const done = approval({ title: "Yêu cầu một", status: "approved", decided_via: "hub" });
      state.items = [done, ...state.items.slice(1)];
      return HttpResponse.json(done);
    }),
  );
  renderAt("/hub/engine");

  await press("Duyệt");

  await vi.waitFor(async () =>
    expect(await rows()).toEqual({
      titles: ["Yêu cầu hai", "Yêu cầu một"],
      current: ["Yêu cầu một"],
    }),
  );
  expect(screen.getByRole("article", { name: "Yêu cầu một" })).toBeVisible();
  expect(screen.queryByRole("button", { name: "Duyệt" })).toBeNull();
});

test("a decision made on Telegram shows by itself", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const state = serveApprovals();
  renderAt("/hub/engine");
  const item = await card();
  state.items = [
    approval({
      status: "approved",
      decided_via: "telegram",
      decided_at: "2026-12-22T04:00:00Z",
    }),
  ];

  await act(async () => {
    await vi.advanceTimersByTimeAsync(30_000);
  });

  expect(await within(item).findByText("Đã duyệt qua Telegram")).toBeVisible();
  expect(within(item).queryByRole("button")).toBeNull();
});

test("the buttons go away when time runs out on an open page", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  serveApprovals([approval({ expires_at: new Date(Date.now() + 5000).toISOString() })]);
  renderAt("/hub/engine");
  const item = await card();
  expect(within(item).getByRole("button", { name: "Duyệt" })).toBeEnabled();

  await act(async () => {
    await vi.advanceTimersByTimeAsync(6000);
  });

  expect(within(item).getByText("Đã hết hạn")).toBeVisible();
  expect(within(item).queryByRole("button")).toBeNull();
});

test("the timeline has the two moments that are known: asked, then decided", async () => {
  serveApprovals([
    approval({ status: "rejected", decided_via: "hub", decided_at: "2026-12-22T04:10:00Z" }),
  ]);
  renderAt("/hub/engine");

  const steps = within(await screen.findByRole("list", { name: "Dòng thời gian" }));
  const [asked, decided, ...rest] = await steps.findAllByRole("listitem");

  expect(rest).toEqual([]);
  expect(asked).toHaveTextContent("Tạo yêu cầu");
  expect(asked).toHaveTextContent("10:51");
  expect(asked).toHaveTextContent("learning.morning-plan.manual-20261222T035122Z");
  expect(decided).toHaveTextContent("Quyết định");
  expect(decided).toHaveTextContent("11:10");
  expect(decided).toHaveTextContent("Đã từ chối qua Hub");
});

test("known fields are named in Vietnamese, an unknown one keeps its name", async () => {
  serveApprovals([approval({ details: { stop_loss: "95600", la_lam: "x" } })]);
  renderAt("/hub/engine");

  const item = within(await card());
  const names = item.getAllByRole("term").map((term) => term.textContent);

  expect(names).toEqual(["Cắt lỗ", "la_lam"]);
});

test("details that are empty or nested do not break the page", async () => {
  serveApprovals([
    approval({ details: {} }),
    approval({
      id: OTHER_ID,
      title: "Lồng nhau",
      details: { tasks: ["Ôn SQL", "Đọc docs"], none: null, deep: { a: { b: [1] } }, list: [{}] },
    }),
  ]);
  renderAt("/hub/engine");
  expect(within(await card()).queryAllByRole("term")).toEqual([]);

  await userEvent
    .setup()
    .click(await within(await list()).findByRole("link", { name: /Lồng nhau/ }));

  const item = within(await screen.findByRole("article", { name: "Lồng nhau" }));
  expect(item.getByText("Ôn SQL, Đọc docs")).toBeVisible();
  expect(item.getByText("—")).toBeVisible();
  expect(item.getByText('{"a":{"b":[1]}}')).toBeVisible();
});

test("a list that cannot be loaded says so", async () => {
  serve([CORE]);
  server.use(http.get(APPROVALS_URL, () => problem("internal", 500)));
  renderAt("/hub/engine");

  expect(await screen.findByRole("alert")).toHaveTextContent("Không tải được danh sách duyệt.");
});

test("a full list says that older requests are left out", async () => {
  const hex = (n: number) => n.toString(16).padStart(12, "0");
  const many = Array.from({ length: 50 }, (_, n) =>
    approval({ id: `00000000-0000-4000-8000-${hex(n)}`, status: "expired" }),
  );
  serveApprovals(many);
  renderAt("/hub/engine");

  expect(await screen.findByText("Chỉ hiện 50 yêu cầu gần nhất.")).toBeVisible();
});

test("a card that has just appeared takes no press: it may be meant for what stood there", async () => {
  const sent = vi.fn();
  serveApprovals();
  server.use(
    http.post(DECISION_URL, () => {
      sent();
      return HttpResponse.json(approval({ status: "approved", decided_via: "hub" }));
    }),
  );
  renderAt("/hub/engine");
  const item = await card();

  await userEvent.setup().click(within(item).getByRole("button", { name: "Duyệt" }));
  expect(within(item).getByRole("button", { name: "Duyệt" })).toBeEnabled();
  expect(sent).not.toHaveBeenCalled();

  await press("Duyệt", item);
  expect(await within(item).findByText("Đã duyệt qua Hub")).toBeVisible();
  expect(sent).toHaveBeenCalledOnce();
});

test("the result of a decision is announced and takes the focus the button had", async () => {
  serveApprovals();
  server.use(
    http.post(DECISION_URL, () =>
      HttpResponse.json(approval({ status: "approved", decided_via: "hub" })),
    ),
  );
  renderAt("/hub/engine");
  const item = await card();
  const result = within(item).getByRole("status");

  await press("Duyệt", item);

  await waitFor(() => expect(result).toHaveTextContent("Đã duyệt qua Hub"));
  await waitFor(() => expect(result).toHaveFocus());
});

test("a decision that was stored but whose answer was lost is not called a failure", async () => {
  const state = serveApprovals();
  server.use(
    http.post(DECISION_URL, () => {
      state.items = [approval({ status: "approved", decided_via: "hub" })];
      return problem("upstream", 502);
    }),
  );
  renderAt("/hub/engine");
  const item = await card();

  await press("Duyệt", item);

  expect(await within(item).findByText("Đã duyệt qua Hub")).toBeVisible();
  await waitFor(() => expect(within(item).getByRole("status")).toHaveFocus());
  expect(screen.queryByRole("alert")).toBeNull();
});

/** A link to a request the service answers with `answer`; the list has only the usual one. */
function serveBrokenLink(answer: () => Response | Promise<Response>) {
  const state = serveApprovals();
  server.use(http.get(`${APPROVALS_URL}/${OTHER_ID}`, answer));
  renderAt(`/hub/engine?approval=${OTHER_ID}`);
  return state;
}

test("after a broken link, the request shown instead is not rebuilt when the page asks again", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  serveBrokenLink(async () => {
    await delay(300);
    return problem("approval-not-found", 404);
  });
  const item = await card();
  const pass = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));

  await pass(29_500);
  // Every moment of the next question, not only its end.
  for (let i = 0; i < 20; i += 1) {
    await pass(100);
    expect(item).toBeInTheDocument();
  }

  expect(screen.getByText(/Không mở được yêu cầu trong liên kết/)).toBeVisible();
});

test("after a broken link, a decision keeps its result on the page", async () => {
  serveBrokenLink(() => problem("approval-not-found", 404));
  server.use(
    http.post(DECISION_URL, () =>
      HttpResponse.json(approval({ status: "approved", decided_via: "hub" })),
    ),
  );
  const item = await card();

  await press("Duyệt", item);

  await waitFor(() => expect(within(item).getByRole("status")).toHaveFocus());
  expect(item).toBeInTheDocument();
});

test("the request of a link that failed never replaces the open one, unless I choose it", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const state = serveBrokenLink(() => problem("internal", 500));
  // A service in trouble is asked a few more times before the page gives up on the link.
  await act(async () => {
    await vi.advanceTimersByTimeAsync(10_000);
  });
  const item = await card();
  const late = approval({ id: OTHER_ID, title: "Yêu cầu khác", expires_at: inHours(1) });
  server.use(http.get(`${APPROVALS_URL}/${OTHER_ID}`, () => HttpResponse.json(late)));
  state.items = [approval(), late];

  await act(async () => {
    await vi.advanceTimersByTimeAsync(31_000);
  });
  const row = await within(await list()).findByRole("link", { name: /Yêu cầu khác/ });
  expect(item).toBeInTheDocument();
  expect(screen.queryByRole("article", { name: "Yêu cầu khác" })).toBeNull();

  await userEvent.setup({ advanceTimers: vi.advanceTimersByTime }).click(row);

  expect(await screen.findByRole("article", { name: "Yêu cầu khác" })).toBeVisible();
  expect(screen.queryByText(/Không mở được/)).toBeNull();
});

test("a list that stops updating says that it may be old", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  serveApprovals();
  renderAt("/hub/engine");
  await card();
  server.use(http.get(APPROVALS_URL, () => problem("internal", 500)));

  await act(async () => {
    await vi.advanceTimersByTimeAsync(31_000);
  });

  expect(await screen.findByText(/có thể đã cũ/)).toBeVisible();
});
