import { screen, within } from "@testing-library/react";
import { expect, test } from "vitest";
import { PROGRESS_REPORT_URL } from "../src/modules/progress/ProgressPage";
import { CORE, renderAt, serve } from "./helpers";

const PROGRESS = {
  name: "progress",
  title: "Tiến độ",
  order: 20,
  status: "available" as const,
  menu: [{ label: "Tiến độ", path: "/hub/progress" }],
};

test("the progress page links to the report and opens it in a new tab", async () => {
  serve([CORE, PROGRESS]);
  renderAt("/hub/progress");

  const link = await screen.findByRole("link", { name: /Mở báo cáo/ });

  expect(link).toHaveAttribute("href", PROGRESS_REPORT_URL);
  expect(link).toHaveAttribute("target", "_blank");
  // WATCH: không có noopener thì trang đích đọc được `window.opener` của Hub.
  expect(link.getAttribute("rel")).toContain("noopener");
});

test("the progress menu entry leads to the progress page", async () => {
  serve([CORE, PROGRESS]);
  renderAt("/hub/core");

  const nav = await screen.findByRole("navigation", { name: "Menu" });

  expect(await within(nav).findByRole("link", { name: "Tiến độ" })).toHaveAttribute(
    "href",
    "/hub/progress",
  );
});
