import { expect, test } from "@playwright/test";

const POWERS = ["Learning", "Trading", "Studio", "Auto engine"];

test.describe("without javascript", () => {
  test.use({ javaScriptEnabled: false });

  test("the landing is complete: every chapter, the hero and all four powers", async ({ page }) => {
    await page.goto("/");

    await expect(page.getByRole("heading", { level: 1, name: "Khánh" })).toBeVisible();
    for (const chapter of ["Nguồn gốc", "Bốn năng lực", "Hồ sơ nhân vật"]) {
      await expect(page.getByRole("heading", { level: 2, name: chapter })).toBeVisible();
    }
    for (const power of POWERS) {
      await expect(page.getByRole("heading", { level: 3, name: power })).toBeVisible();
    }
    await expect(page.getByAltText(/^Siêu anh hùng/)).toBeVisible();
  });
});

test("landing links to the hub", async ({ page }) => {
  await page.goto("/");

  await page.getByRole("link", { name: "Vào Hub" }).first().click();

  await expect(page).toHaveURL(/\/hub\/login/);
});

test("choosing a power shows it in place of the last one", async ({ page }) => {
  await page.goto("/");
  const learning = page.getByRole("region", { name: "Learning" });
  await page.getByRole("button", { name: "Trading" }).scrollIntoViewIfNeeded();
  await expect(learning).toBeVisible();

  // The first press may come before the island has its JavaScript.
  await expect(async () => {
    await page.getByRole("button", { name: "Trading" }).click();
    await expect(page.getByRole("region", { name: "Trading" })).toBeVisible({ timeout: 500 });
  }).toPass();

  await expect(learning).toBeHidden();
  await expect(page.getByRole("button", { name: "Trading" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
});

test.describe("with less motion", () => {
  test.use({ contextOptions: { reducedMotion: "reduce" } });

  test("the hero stays a picture and three is never fetched", async ({ page }) => {
    const scripts: string[] = [];
    page.on("request", (request) => scripts.push(request.url()));
    await page.goto("/");
    // The island has started (it asked for its own code), so it has decided by now.
    await expect.poll(() => scripts.some((url) => url.includes("HeroScene"))).toBe(true);
    await page.waitForLoadState("networkidle");

    expect(scripts.filter((url) => /\/mount\./.test(url))).toEqual([]);
    await expect(page.getByAltText(/^Siêu anh hùng/)).toHaveCSS("opacity", "1");
  });
});

test("nothing scrolls sideways on a phone, and nothing is blocked", async ({ page }) => {
  const blocked: string[] = [];
  page.on("console", (message) => {
    if (/Content Security Policy/.test(message.text())) blocked.push(message.text());
  });
  await page.setViewportSize({ width: 390, height: 844 });

  await page.goto("/");
  await page.waitForLoadState("networkidle");

  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow).toBe(0);
  expect(blocked).toEqual([]);
});
