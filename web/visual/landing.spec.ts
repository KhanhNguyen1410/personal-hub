import { expect, test } from "@playwright/test";
import { LANDING_URL } from "../playwright.visual.config";
import { WIDTHS } from "./hub";

const SHOTS = "../docs/design/shots/step-6";
// The first frame, drawn without a graphics card.
const SLOW_MS = 30_000;
const MOTIONS = { "3d": "no-preference", still: "reduce" } as const;

for (const [width, viewport] of Object.entries(WIDTHS)) {
  for (const [name, reducedMotion] of Object.entries(MOTIONS)) {
    test(`landing ${name} ${width}`, async ({ page }) => {
      await page.setViewportSize(viewport);
      await page.emulateMedia({ reducedMotion });
      await page.goto(LANDING_URL);
      await page.waitForLoadState("networkidle");
      await expect(page.locator(".stage")).toHaveAttribute("data-live", String(name === "3d"), {
        timeout: SLOW_MS,
      });
      // The pictures further down load only when they come near.
      for (const picture of await page.locator("main img:visible").all()) {
        await picture.scrollIntoViewIfNeeded();
        await expect(picture).toHaveJSProperty("complete", true);
      }
      await page.evaluate(() => window.scrollTo({ top: 0, behavior: "instant" }));

      // JPEG: as PNG the long page is over the 500 KB the repository allows for one file.
      const path = `${SHOTS}/landing-${name}-${width}.jpg`;
      await page.screenshot({ path, type: "jpeg", quality: 70, fullPage: true });
    });
  }
}
