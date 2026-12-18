import { expect, test } from "@playwright/test";

test.describe("without javascript", () => {
  test.use({ javaScriptEnabled: false });

  test("landing text is visible", async ({ page }) => {
    await page.goto("/");

    await expect(page.getByRole("heading", { level: 1, name: "Khánh" })).toBeVisible();
    for (const section of ["Kỹ năng", "Dự án", "Liên hệ"]) {
      await expect(page.getByRole("heading", { level: 2, name: section })).toBeVisible();
    }
    await expect(page.getByAltText(/đường chân trời/i)).toBeVisible();
  });
});

test("landing links to the hub", async ({ page }) => {
  await page.goto("/");

  await page.getByRole("link", { name: "Vào Hub" }).click();

  await expect(page).toHaveURL(/\/hub\/login/);
});
