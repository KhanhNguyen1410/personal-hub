import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { HttpResponse, http } from "msw";
import { beforeEach, expect, test } from "vitest";
import { CORE, LEARNING, renderAt, serve } from "./helpers";
import { server } from "./setup";

const EMPTY = { items: [], next_cursor: null };

beforeEach(() => {
  server.use(
    http.get("*/api/learning/v1/notes", () => HttpResponse.json(EMPTY)),
    http.get("*/api/learning/v1/tasks", () => HttpResponse.json(EMPTY)),
  );
});

test("tabs are the pages of the manifest, and the open one is marked", async () => {
  serve([CORE, LEARNING]);
  renderAt("/hub/learning/notes");

  const tabs = await screen.findByRole("navigation", { name: "Trong Learning" });
  const links = within(tabs).getAllByRole("link");

  expect(links.map((link) => link.textContent)).toEqual(["Bảng việc", "Ghi chú", "Tài liệu"]);
  expect(links.map((link) => link.getAttribute("aria-current"))).toEqual([null, "page", null]);
});

test("a tab opens its page", async () => {
  serve([CORE, LEARNING]);
  const router = renderAt("/hub/learning/notes");

  await userEvent.setup().click(await screen.findByRole("link", { name: "Bảng việc" }));

  expect(router.state.location.pathname).toBe("/learning/tasks");
});

test("one page needs no tabs", async () => {
  serve([CORE, { ...LEARNING, menu: LEARNING.menu.slice(0, 1) }]);
  renderAt("/hub/learning/tasks");

  await screen.findByRole("link", { name: "Learning" });

  expect(screen.queryByRole("navigation", { name: "Trong Learning" })).toBeNull();
});

test("the page still works when the service is down and has no manifest", async () => {
  serve([CORE, { ...LEARNING, status: "unavailable", menu: [] }]);
  renderAt("/hub/learning/notes");

  expect(await screen.findByRole("heading", { level: 1, name: "Learning" })).toBeVisible();
  expect(screen.queryByRole("navigation", { name: "Trong Learning" })).toBeNull();
});
