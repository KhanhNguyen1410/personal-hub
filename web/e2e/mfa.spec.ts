import { expect, test } from "@playwright/test";
import { createUser, enrollMfa, menuItem, resetMfa, submitCode, submitLogin } from "./support";
import { totp } from "./totp";

// Its own user: the one the other tests share must keep logging in without a code.
const USER = "e2e-mfa";
const PASSWORD = "e2e-mfa-password";

test.describe("two-factor login", () => {
  let phone: { secret: string; recoveryCodes: string[] };

  test.beforeAll(async () => {
    createUser(USER, PASSWORD);
    resetMfa(USER);
    phone = await enrollMfa(USER);
  });

  test.afterAll(() => resetMfa(USER));

  test("the password alone does not open the Hub", async ({ page }) => {
    await submitLogin(page, USER, PASSWORD);

    await expect(page.getByLabel(/Mã xác thực/)).toBeVisible();
    await page.goto("/hub/core");
    await expect(page).toHaveURL(/\/hub\/login/);
  });

  test("password and code open the Hub, and the code works only once", async ({
    page,
    browser,
  }) => {
    // One step ahead: the current code may be the one that confirmed the device.
    const code = totp(phone.secret, 1);
    await submitLogin(page, USER, PASSWORD);
    await submitCode(page, code);
    await expect(menuItem(page, "Tổng quan")).toBeVisible();

    const other = await browser.newPage();
    await submitLogin(other, USER, PASSWORD);
    await submitCode(other, code);
    await expect(other.getByRole("alert")).toContainText("Mã sai hoặc đã dùng");
    await other.close();
  });

  test("a recovery code opens the Hub", async ({ page }) => {
    await submitLogin(page, USER, PASSWORD);
    await submitCode(page, phone.recoveryCodes[0] as string);

    await expect(menuItem(page, "Tổng quan")).toBeVisible();
  });
});
