import { expect, test } from "@playwright/test";
import { loggedIn } from "./support";

test("fonts come from the Hub itself and its CSP lets them in", async ({ page }) => {
  const refused: string[] = [];
  page.on("console", (message) => {
    if (message.text().includes("Content Security Policy")) refused.push(message.text());
  });
  await loggedIn(page);

  const loaded = await page.evaluate(async () => {
    await document.fonts.ready;
    return [...document.fonts].filter((font) => font.status === "loaded").map((f) => f.family);
  });

  expect(loaded.some((family) => family.includes("Be Vietnam Pro"))).toBe(true);
  expect(refused).toEqual([]);
});

test.describe("on a phone", () => {
  test.use({ viewport: { width: 390, height: 844 } });

  test("the account buttons stay reachable and nothing scrolls sideways", async ({ page }) => {
    await loggedIn(page);

    await expect(page.getByRole("button", { name: "Đăng xuất", exact: true })).toBeInViewport({
      ratio: 1,
    });
    await expect(page.getByRole("link", { name: "Bảo mật" })).toBeInViewport({ ratio: 1 });
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(overflow).toBe(0);
  });
});
