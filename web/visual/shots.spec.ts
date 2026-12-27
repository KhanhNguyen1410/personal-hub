import { expect, test } from "@playwright/test";
import { sampleHub, WIDTHS } from "./hub";

// One folder a step: change it when a step of docs/plan-ui.md starts, and the earlier pictures stay.
const SHOTS = "../docs/design/shots/step-3";

const PAGES = [
  { name: "learning", path: "/hub/learning/tasks", ready: "So sánh Temporal với cron" },
  { name: "task", path: "/hub/learning/tasks/t2", ready: "Sửa việc" },
  { name: "notes", path: "/hub/learning/notes", ready: "Mỗi service một schema" },
  { name: "note", path: "/hub/learning/notes/n1", ready: "Đặt việc gì vào activity" },
  { name: "note-edit", path: "/hub/learning/notes/n1/edit", ready: "Đặt việc gì vào activity" },
  { name: "documents", path: "/hub/learning/documents", ready: "So do he thong.png" },
];

for (const [width, viewport] of Object.entries(WIDTHS)) {
  for (const { name, path, ready } of PAGES) {
    test(`${name} ${width}`, async ({ page }) => {
      await page.setViewportSize(viewport);
      await sampleHub(page);
      await page.goto(path);
      await expect(page.getByText(ready).last()).toBeVisible();
      await page.evaluate(() => document.fonts.ready);
      await page.waitForLoadState("networkidle");

      await page.screenshot({ path: `${SHOTS}/${name}-${width}.png`, fullPage: true });
    });
  }
}
