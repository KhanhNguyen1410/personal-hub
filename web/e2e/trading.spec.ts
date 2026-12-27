import { expect, test } from "@playwright/test";
import { isRunning, loggedIn, openTab, startService, stopService } from "./support";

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
  // WATCH: với worker thật, kill switch huỷ lệnh và đóng vị thế giả.
  if (isRunning("trading-worker")) {
    throw new Error("stop trading-worker before the e2e tests: this one engages the kill switch");
  }
});

test.afterAll(() => {
  if (stoppedTemporal) startService("temporal");
});

const QUARTER_MS = 15 * 60_000;

/** Flat candles up to now; only the newest close differs, so it can be looked for. */
function candles(symbol: string, interval: string, lastClose: string) {
  const newest = Math.floor(Date.now() / QUARTER_MS) * QUARTER_MS;
  const opens = Array.from({ length: 50 }, (_, n) => newest - (49 - n) * QUARTER_MS);
  return {
    symbol,
    interval,
    candles: opens.map((at) => ({
      open_at: new Date(at).toISOString(),
      open: "50000",
      high: "50200",
      low: "49900",
      close: at === newest ? lastClose : "50000",
      volume: "1",
    })),
  };
}

test("trading: the chart draws the candles of the chosen pair and says it is paper", async ({
  page,
}) => {
  // CI must not call the exchange, and this is the one route of the API that does.
  await page.route("**/api/trading/v1/candles?*", (route) => {
    const query = new URL(route.request().url()).searchParams;
    const symbol = query.get("symbol") ?? "";
    const close = symbol === "ETHUSDT" ? "50123.4" : "50100.5";
    return route.fulfill({ json: candles(symbol, query.get("interval") ?? "", close) });
  });
  await loggedIn(page);
  await openTab(page, "Trading", "Biểu đồ");

  const btc = page.getByRole("figure", { name: /Nến 15m của BTCUSDT, giá mới nhất 50100\.5/ });
  await expect(btc.locator("canvas").first()).toBeVisible();
  await expect(page.getByText("Giả lập", { exact: true })).toBeVisible();

  // The real library, a real pointer: the candle under it is read out as the service wrote it.
  await expect(page.getByText("Chọn một nến để xem giá")).toBeVisible();
  const box = await btc.boundingBox();
  if (!box) throw new Error("the chart has no size");
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  await expect(page.getByText(/mở 50000, cao 50200, thấp 49900, đóng 50000/)).toBeVisible();
  await page.mouse.move(0, 0);
  await expect(page.getByText("Chọn một nến để xem giá")).toBeVisible();

  await page.getByRole("radio", { name: "ETHUSDT" }).check();
  await expect(
    page.getByRole("figure", { name: /của ETHUSDT, giá mới nhất 50123\.4/ }),
  ).toBeVisible();
});

test("trading: journal, detail, then the kill switch without Temporal", async ({ page }) => {
  await loggedIn(page);
  await openTab(page, "Trading", "Nhật ký lệnh");

  const closed = page
    .getByRole("row")
    .filter({ hasText: "e2e_seed" })
    .filter({ hasText: "Đã đóng" });
  await expect(closed).toContainText("12.5");
  await closed.getByRole("button").click();
  const steps = page.getByRole("list", { name: "Các bước của lệnh" });
  await expect(steps).toContainText("Đã thấy lệnh cắt lỗ");
  await expect(steps).toContainText("Đóng vị thế");

  await openTab(page, "Trading", "Tài khoản");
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
