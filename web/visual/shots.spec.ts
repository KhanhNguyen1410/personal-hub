import { expect, test } from "@playwright/test";
import { sampleHub, TROUBLED, WIDTHS } from "./hub";

// One folder a step: change it when a step of docs/plan-ui.md starts, and the earlier pictures stay.
const SHOTS = "../docs/design/shots/step-4";

const PAGES = [
  { name: "trading", path: "/hub/trading/chart", ready: "Vào lệnh giấy" },
  {
    name: "trading-troubled",
    path: "/hub/trading/chart",
    ready: "Lãi/lỗ tạm tính",
    changed: TROUBLED,
  },
  { name: "journal", path: "/hub/trading/journal", ready: "Không được duyệt" },
  { name: "account", path: "/hub/trading/account", ready: "Lệnh hôm nay" },
  { name: "account-troubled", path: "/hub/trading/account", ready: "Thiếu", changed: TROUBLED },
];

for (const [width, viewport] of Object.entries(WIDTHS)) {
  for (const { name, path, ready, changed } of PAGES) {
    test(`${name} ${width}`, async ({ page }) => {
      await page.setViewportSize(viewport);
      await sampleHub(page, changed);
      await page.goto(path);
      await expect(page.getByText(ready).last()).toBeVisible();
      await page.evaluate(() => document.fonts.ready);
      await page.waitForLoadState("networkidle");

      await page.screenshot({ path: `${SHOTS}/${name}-${width}.png`, fullPage: true });
    });
  }
}
