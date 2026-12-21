import { act, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { HttpResponse, http } from "msw";
import { afterEach, expect, test, vi } from "vitest";
import { CORE, DEMO, LEARNING, type RegistryService, renderAt, serve } from "./helpers";
import { server } from "./setup";

afterEach(() => {
  vi.useRealTimers();
});

const DEAD_DEMO: RegistryService = { ...DEMO, status: "unavailable", menu: [] };

test("menu follows registry order", async () => {
  serve([DEMO, CORE]); // the server sorts; the client must keep what it is given
  renderAt("/hub/core");

  const nav = await screen.findByRole("navigation", { name: "Menu" });
  const links = await within(nav).findAllByRole("link");

  expect(links.map((link) => link.textContent)).toEqual(["Demo", "Tổng quan"]);
});

test("unavailable service is shown disabled with badge", async () => {
  serve([CORE, DEAD_DEMO]);
  renderAt("/hub/core");

  const item = await screen.findByRole("link", { name: /Demo/ });

  expect(item).toHaveAttribute("data-status", "unavailable");
  expect(item).toHaveAttribute("aria-disabled", "true");
  expect(within(item).getByText("unavailable")).toBeVisible();
});

test("clicking an unavailable service does not navigate", async () => {
  serve([CORE, DEAD_DEMO]);
  const router = renderAt("/hub/core");

  await userEvent.setup().click(await screen.findByRole("link", { name: /Demo/ }));

  expect(router.state.location.pathname).toBe("/core");
});

test("an available service navigates to its page", async () => {
  serve([CORE, DEMO]);
  const router = renderAt("/hub/core");

  await userEvent.setup().click(await screen.findByRole("link", { name: "Demo" }));

  expect(router.state.location.pathname).toBe("/demo");
});

test("service with several pages shows them as sub-links", async () => {
  serve([CORE, LEARNING]);
  renderAt("/hub/core");

  const nav = await screen.findByRole("navigation", { name: "Menu" });
  const sublist = await within(nav).findByRole("list", { name: "Học tập" });

  expect(
    within(sublist)
      .getAllByRole("link")
      .map((link) => link.textContent),
  ).toEqual(["Kanban", "Ghi chú", "Tài liệu"]);
});

test("service with one page has no sub-list", async () => {
  serve([CORE, DEMO]);
  renderAt("/hub/core");

  const nav = await screen.findByRole("navigation", { name: "Menu" });
  await within(nav).findByRole("link", { name: "Demo" });

  expect(within(nav).queryByRole("list", { name: "Demo" })).toBeNull();
  expect(within(nav).getAllByRole("list")).toHaveLength(1);
});

test("a sub-link navigates to its page", async () => {
  serve([CORE, LEARNING]);
  const router = renderAt("/hub/core");

  await userEvent.setup().click(await screen.findByRole("link", { name: "Kanban" }));

  expect(router.state.location.pathname).toBe("/learning/tasks");
});

test("service without frontend module shows placeholder", async () => {
  serve([CORE, DEMO]);
  renderAt("/hub/demo");

  expect(await screen.findByTestId("module-missing")).toHaveTextContent("Module chưa có giao diện");
});

test("menu updates when registry changes on next poll", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const state = serve([CORE, DEMO]);
  renderAt("/hub/core");
  expect(await screen.findByRole("link", { name: "Demo" })).toHaveAttribute(
    "data-status",
    "available",
  );

  state.services = [CORE, DEAD_DEMO];
  await act(async () => {
    await vi.advanceTimersByTimeAsync(10_000);
  });

  expect(await screen.findByRole("link", { name: /Demo/ })).toHaveAttribute(
    "data-status",
    "unavailable",
  );
});

test("registry failure keeps the shell usable", async () => {
  serve([CORE]);
  server.use(http.get("*/api/core/v1/registry", () => new HttpResponse(null, { status: 500 })));
  renderAt("/hub/core");

  expect(await screen.findByRole("alert")).toHaveTextContent("Không tải được menu");
});

test("core overview logs out everywhere", async () => {
  serve([CORE]);
  let called = false;
  server.use(
    http.post("*/api/core/v1/auth/logout-all", () => {
      called = true;
      return new HttpResponse(null, { status: 204 });
    }),
  );
  const router = renderAt("/hub/core");

  await userEvent
    .setup()
    .click(await screen.findByRole("button", { name: "Đăng xuất mọi thiết bị" }));

  await screen.findByRole("button", { name: "Đăng nhập" });
  expect(called).toBe(true);
  expect(router.state.location.pathname).toBe("/login");
});
