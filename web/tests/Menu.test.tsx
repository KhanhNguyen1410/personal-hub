import { act, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { HttpResponse, http } from "msw";
import { afterEach, expect, test, vi } from "vitest";
import { CORE, DEMO, LEARNING, type RegistryService, renderAt, serve } from "./helpers";
import { server } from "./setup";

afterEach(() => {
  vi.useRealTimers();
});

function serveNotes() {
  server.use(
    http.get("*/api/learning/v1/notes", () => HttpResponse.json({ items: [], next_cursor: null })),
  );
}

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
  expect(within(item).getByText("Không phản hồi")).toBeVisible();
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

test("the service of the open page is marked, whichever of its pages is open", async () => {
  serveNotes();
  serve([CORE, LEARNING]);
  renderAt("/hub/learning/notes"); // the menu link itself points at /learning/tasks

  expect(await screen.findByRole("link", { name: "Learning" })).toHaveAttribute(
    "aria-current",
    "page",
  );
  expect(screen.getByRole("link", { name: "Tổng quan" })).not.toHaveAttribute("aria-current");
});

test("a service whose name starts like another one is not marked with it", async () => {
  serve([CORE, { ...DEMO, name: "dem", title: "Dem", menu: [{ label: "Dem", path: "/hub/dem" }] }]);
  renderAt("/hub/demo");

  expect(await screen.findByRole("link", { name: "Dem" })).not.toHaveAttribute("aria-current");
});

test("every service has an icon, in its module's colour or the neutral one", async () => {
  serve([CORE, LEARNING, DEMO]);
  renderAt("/hub/core");

  const known = await screen.findByRole("link", { name: "Learning" });
  const unknown = screen.getByRole("link", { name: "Demo" });

  expect(known.querySelector("svg")).toHaveAttribute("data-tone", "sky");
  expect(unknown.querySelector("svg")).toHaveAttribute("data-tone", "neutral");
});

test("auto engine says nothing when no approval waits", async () => {
  serve([CORE]);
  renderAt("/hub/core");

  const item = await screen.findByRole("link", { name: "Auto engine" });

  expect(item).toHaveTextContent(/^Auto engine$/);
});

test("the foot of the sidebar names the user and leads to security", async () => {
  serve([CORE]);
  renderAt("/hub/demo");

  const foot = await screen.findByRole("group", { name: "Tài khoản" });

  expect(await within(foot).findByText("khanh")).toBeInTheDocument();
  expect(within(foot).getByRole("link", { name: "Bảo mật" })).toBeVisible();
  expect(within(foot).getByRole("button", { name: "Đăng xuất" })).toBeVisible();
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
