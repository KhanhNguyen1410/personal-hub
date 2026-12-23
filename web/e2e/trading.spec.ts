import { expect, test } from "@playwright/test";
import { isRunning, loggedIn, menuItem, startService, stopService } from "./support";

// Needs `make e2e-seed-trading`. No trading-worker: the kill switch records the halt and, with
// Temporal stopped, the API must say that closing positions has NOT started (503).
// WATCH: the test leaves the kill switch ON. Releasing needs a worker snapshot; a test must not
// switch it off behind the API's back.
const NOT_STARTED = "Đã chặn lệnh mới, đóng vị thế chưa bắt đầu — bấm lại";
// The API waits 10 s for Temporal before it answers 503.
const KILL_ANSWER_MS = 30_000;

test.setTimeout(120_000);

let stoppedTemporal = false;

test.beforeAll(() => {
  // WATCH: với worker thật, kill switch huỷ lệnh và đóng vị thế trên testnet.
  if (isRunning("trading-worker")) {
    throw new Error("stop trading-worker before the e2e tests: this one engages the kill switch");
  }
});

test.afterAll(() => {
  if (stoppedTemporal) startService("temporal");
});

test("trading: journal, detail, then the kill switch without Temporal", async ({ page }) => {
  await loggedIn(page);
  await menuItem(page, "Nhật ký lệnh").click();

  const closed = page
    .getByRole("row")
    .filter({ hasText: "e2e_seed" })
    .filter({ hasText: "Đã đóng" });
  await expect(closed).toContainText("12.5");
  await closed.getByRole("button").click();
  const steps = page.getByRole("list", { name: "Các bước của lệnh" });
  await expect(steps).toContainText("Đã thấy stop-loss");
  await expect(steps).toContainText("Đóng vị thế");

  await menuItem(page, "Tài khoản").click();
  if (isRunning("temporal")) {
    stoppedTemporal = true;
    stopService("temporal");
  }
  await page.getByRole("button", { name: "Bật kill switch" }).click();
  const confirm = page.getByRole("alertdialog", { name: "Xác nhận kill switch" });
  await confirm.getByRole("button", { name: "Xác nhận dừng giao dịch" }).click();

  await expect(page.getByRole("alert").filter({ hasText: NOT_STARTED })).toBeVisible({
    timeout: KILL_ANSWER_MS,
  });
  await expect(page.getByText("Đang dừng giao dịch")).toBeVisible();
});
