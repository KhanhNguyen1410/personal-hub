import { expect, test } from "@playwright/test";
import { loggedIn, menuItem, openTab } from "./support";

test.setTimeout(60_000);

test("a task due today is finished and undone from the overview", async ({ page }) => {
  const title = `e2e-${Date.now()}-han-hom-nay`;
  page.on("dialog", (dialog) => void dialog.accept());
  await loggedIn(page);
  await openTab(page, "Learning", "Bảng việc");
  await page.getByRole("textbox", { name: "Thêm task" }).fill(title);
  await page.getByRole("textbox", { name: "Thêm task" }).press("Enter");
  await page.getByRole("link", { name: title }).click();
  // The day in Vietnam, which is what the overview goes by.
  const today = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Ho_Chi_Minh" }).format();
  await page.getByLabel("Hạn").fill(today);
  await page.getByRole("button", { name: "Lưu" }).click();
  await expect(page.getByText("Đã lưu")).toBeVisible();

  await menuItem(page, "Tổng quan").click();
  const circle = page.getByRole("button", { name: `Xong: ${title}` });
  const moved = () =>
    page.waitForResponse((r) => r.url().includes("/move") && r.request().method() === "POST");

  const finishing = moved();
  await circle.click();
  expect((await finishing).status()).toBe(200);
  await expect(circle).toHaveAttribute("aria-pressed", "true");

  const undoing = moved();
  await circle.click();
  expect((await undoing).status()).toBe(200);
  await expect(circle).toHaveAttribute("aria-pressed", "false");

  await page.getByRole("link", { name: title }).click();
  await page.getByRole("button", { name: "Xoá" }).click();
  await expect(page.getByRole("link", { name: title })).toHaveCount(0);
});
