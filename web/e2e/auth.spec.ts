import { expect, test } from "@playwright/test";
import { loggedIn, login, menuItem } from "./support";

test("login → menu → logout", async ({ page }) => {
  await page.goto("/hub/");
  await expect(page).toHaveURL(/\/hub\/login/);

  await login(page);
  await expect(menuItem(page, "Tổng quan")).toBeVisible();

  await page.getByRole("button", { name: "Đăng xuất", exact: true }).click();
  await expect(page).toHaveURL(/\/hub\/login/);

  // The refresh cookie was really cleared, so the shell cannot restore a session.
  await page.goto("/hub/core");
  await expect(page).toHaveURL(/\/hub\/login/);
});

test("reload keeps the session", async ({ page }) => {
  await loggedIn(page);

  await page.reload();

  await expect(menuItem(page, "Tổng quan")).toBeVisible();
  await expect(page).not.toHaveURL(/login/);
});

test("wrong password shows the server's message", async ({ page }) => {
  await login(page, "definitely-wrong");

  await expect(page.getByRole("alert")).toContainText("Invalid username or password");
});

test("two tabs reloaded together both keep the session", async ({ context }) => {
  const first = await context.newPage();
  await loggedIn(first);
  const second = await context.newPage();
  await second.goto("/hub/core");
  await expect(menuItem(second, "Tổng quan")).toBeVisible();

  // Both tabs lose their in-memory token and refresh at once; Web Locks must let only one go.
  await Promise.all([first.reload(), second.reload()]);

  await expect(menuItem(first, "Tổng quan")).toBeVisible();
  await expect(menuItem(second, "Tổng quan")).toBeVisible();
});
