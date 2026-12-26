import { expect, type Page, test } from "@playwright/test";
import { sampleHub, WIDTHS } from "./hub";

// One folder a step: change it when a step of docs/plan-ui.md starts, and the earlier pictures stay.
const SHOTS = "../docs/design/shots/step-2";

async function finishFirstTask(page: Page): Promise<void> {
  await page.getByRole("button", { name: /^Xong: Đọc lại/ }).click();
  await expect(page.getByText("Còn 2 việc")).toBeVisible();
}

const PAGES: { name: string; path: string; ready: string; prepare?: typeof finishFirstTask }[] = [
  { name: "login", path: "/hub/login", ready: "Vào căn cứ" },
  { name: "overview", path: "/hub/core", ready: "Còn 3 việc", prepare: finishFirstTask },
  { name: "engine", path: "/hub/approvals", ready: "Từ chối" },
  { name: "security", path: "/hub/security", ready: "Phiên đăng nhập" },
];

for (const [width, viewport] of Object.entries(WIDTHS)) {
  for (const { name, path, ready, prepare } of PAGES) {
    test(`${name} ${width}`, async ({ page }) => {
      await page.setViewportSize(viewport);
      await sampleHub(page);
      await page.goto(path);
      await expect(page.getByText(ready)).toBeVisible();
      await prepare?.(page);
      await page.evaluate(() => document.fonts.ready);
      await page.waitForLoadState("networkidle");

      await page.screenshot({ path: `${SHOTS}/${name}-${width}.png`, fullPage: true });
    });
  }
}
