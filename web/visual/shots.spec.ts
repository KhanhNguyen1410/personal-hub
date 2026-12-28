import { expect, test } from "@playwright/test";
import { REJECTED_ID, sampleHub, WIDTHS } from "./hub";

// One folder a step: change it when a step of docs/plan-ui.md starts, and the earlier pictures stay.
const SHOTS = "../docs/design/shots/step-5";

const PAGES = [
  { name: "engine", path: "/hub/engine", ready: "Danh sách yêu cầu" },
  {
    name: "engine-learning",
    path: "/hub/engine?approval=8c4f2a5e-9d7b-4c3a-a1e0-f6b2d3c4e5f6",
    ready: "Dòng thời gian",
  },
  { name: "engine-rejected", path: `/hub/engine?approval=${REJECTED_ID}`, ready: "Dòng thời gian" },
];

for (const [width, viewport] of Object.entries(WIDTHS)) {
  for (const { name, path, ready } of PAGES) {
    test(`${name} ${width}`, async ({ page }) => {
      await page.setViewportSize(viewport);
      await sampleHub(page);
      await page.goto(path);
      await expect(page.getByLabel(ready)).toBeVisible();
      await page.evaluate(() => document.fonts.ready);
      await page.waitForLoadState("networkidle");

      await page.screenshot({ path: `${SHOTS}/${name}-${width}.png`, fullPage: true });
    });
  }
}
