import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { HttpResponse, http } from "msw";
import { expect, test } from "vitest";
import { APPROVAL_ID, notification } from "./approvals/support";
import { CORE, renderAt, serve } from "./helpers";
import { server } from "./setup";

const NOTIFICATIONS_URL = "*/api/core/v1/notifications";
const PLAN = notification({
  id: "00000000-0000-4000-8000-0000000000c1",
  event: "learning.morning_plan",
  title: "Kế hoạch ngày 22/12",
  body: "Quá hạn (1)",
  approval_id: null,
});

function serveNotifications(items = [notification(), PLAN]) {
  serve([CORE]);
  const state = { items, read: [] as string[] };
  server.use(
    http.get(NOTIFICATIONS_URL, () =>
      HttpResponse.json(
        { items: state.items, next_cursor: null },
        {
          headers: {
            "X-Unread-Count": String(state.items.filter((item) => !item.read_at).length),
          },
        },
      ),
    ),
    http.post(`${NOTIFICATIONS_URL}/:id/read`, ({ params }) => {
      state.read.push(String(params.id));
      state.items = state.items.map((item) =>
        item.id === params.id ? { ...item, read_at: "2026-12-22T04:00:00Z" } : item,
      );
      return new HttpResponse(null, { status: 204 });
    }),
  );
  return state;
}

test("bell shows unread count and marks a notification read on click", async () => {
  const state = serveNotifications();
  renderAt("/hub/core");
  const user = userEvent.setup();

  const bell = await screen.findByRole("button", { name: "Thông báo: 2 chưa đọc" });
  await user.click(bell);
  const list = await screen.findByRole("list", { name: "Thông báo" });
  await user.click(within(list).getByRole("button", { name: /Kế hoạch ngày 22\/12/ }));

  expect(state.read).toEqual([PLAN.id]);
  expect(await screen.findByRole("button", { name: "Thông báo: 1 chưa đọc" })).toBeVisible();
});

test("a notification about an approval leads to that very request", async () => {
  serveNotifications();
  const router = renderAt("/hub/core");
  const user = userEvent.setup();

  await user.click(await screen.findByRole("button", { name: /^Thông báo/ }));
  await user.click(await screen.findByRole("button", { name: /Có yêu cầu cần duyệt/ }));

  await waitFor(() => expect(router.state.location.pathname).toBe("/engine"));
  expect(router.state.location.search).toEqual({ approval: APPROVAL_ID });
});

test("no notification says so", async () => {
  serveNotifications([]);
  renderAt("/hub/core");

  await userEvent.setup().click(await screen.findByRole("button", { name: "Thông báo" }));

  expect(await screen.findByText("Chưa có thông báo.")).toBeVisible();
});
