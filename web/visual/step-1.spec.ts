import { expect, test } from "@playwright/test";
import { sampleHub, WIDTHS } from "./hub";

const SHOTS = "../docs/design/shots/step-1";
const PAGES = {
  overview: "/hub/core",
  learning: "/hub/learning/tasks",
  engine: "/hub/approvals",
  note: "/hub/learning/notes/new",
  account: "/hub/trading/account",
};

for (const [width, viewport] of Object.entries(WIDTHS)) {
  for (const [name, path] of Object.entries(PAGES)) {
    test(`${name} ${width}`, async ({ page }) => {
      await page.setViewportSize(viewport);
      await sampleHub(page);
      await page.goto(path);
      await expect(page.getByText("1 chờ")).toBeAttached();
      await page.evaluate(() => document.fonts.ready);

      await page.screenshot({ path: `${SHOTS}/${name}-${width}.png` });
    });
  }
}
