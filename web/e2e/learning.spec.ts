import { expect, type Page, test } from "@playwright/test";
import { loggedIn, openTab, reload } from "./support";

// WATCH: the dev DB is not cleaned between runs, so every record has a unique title and each test
// deletes what it made. Every confirm() (delete, leaving an unsaved note) is accepted.
test.setTimeout(60_000);

const unique = (name: string) => `e2e-${Date.now()}-${name}`;

test.beforeEach(async ({ page }) => {
  page.on("dialog", (dialog) => void dialog.accept());
  await loggedIn(page);
});

test("kanban: add, move with the keyboard, survives reload", async ({ page }) => {
  const title = unique("card");
  await openTab(page, "Learning", "Bảng việc");
  const todo = page.getByRole("region", { name: "Cần làm" });
  const doing = page.getByRole("region", { name: "Đang làm" });

  await page.getByRole("textbox", { name: "Việc mới" }).fill(title);
  await page.getByRole("textbox", { name: "Việc mới" }).press("Enter");
  await expect(todo.getByRole("link", { name: title })).toBeVisible();

  // Space lifts the card, ArrowRight goes to the next column, Space drops it.
  const moved = page.waitForResponse(
    (response) => response.url().includes("/move") && response.request().method() === "POST",
  );
  await page.getByRole("button", { name: `Di chuyển ${title}` }).focus();
  await page.keyboard.press("Space");
  await page.keyboard.press("ArrowRight");
  await page.keyboard.press("Space");
  expect((await moved).status()).toBe(200);

  await reload(page);
  await expect(doing.getByRole("link", { name: title })).toBeVisible();

  await doing.getByRole("link", { name: title }).click();
  await page.getByRole("button", { name: "Xoá" }).click();
  await expect(page.getByRole("region", { name: "Đang làm" })).toBeVisible();
  await expect(page.getByRole("link", { name: title })).toHaveCount(0);
});

async function addTask(page: Page, title: string) {
  const box = page.getByRole("textbox", { name: "Việc mới" });
  await box.fill(title);
  await box.press("Enter");
  await expect(page.getByRole("link", { name: title })).toBeVisible();
}

async function deleteTask(page: Page, title: string) {
  await page.getByRole("link", { name: title }).click();
  await page.getByRole("button", { name: "Xoá" }).click();
  await expect(page.getByRole("link", { name: title })).toHaveCount(0);
}

test("kanban: a double click on the button moves one card only", async ({ page }) => {
  const below = unique("duoi");
  const above = unique("tren");
  await openTab(page, "Learning", "Bảng việc");
  await addTask(page, below);
  await addTask(page, above); // new cards go on top, so `below` slides into its place
  const moves: string[] = [];
  page.on("request", (request) => {
    if (request.url().includes("/move")) moves.push(request.url());
  });

  await page.getByRole("button", { name: `Bắt đầu: ${above}` }).dblclick();

  const doing = page.getByRole("region", { name: "Đang làm" });
  await expect(doing.getByRole("link", { name: above })).toBeVisible();
  await reload(page);
  await expect(doing.getByRole("link", { name: above })).toBeVisible();
  await expect(
    page.getByRole("region", { name: "Cần làm" }).getByRole("link", { name: below }),
  ).toBeVisible();
  expect(moves).toHaveLength(1);

  await deleteTask(page, above);
  await deleteTask(page, below);
});

test("kanban: a title of 200 letters stays inside its card on a phone", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const title = unique("dai").padEnd(200, "W");
  await openTab(page, "Learning", "Bảng việc");
  await addTask(page, title);

  const link = await page.getByRole("link", { name: title }).boundingBox();
  const card = await page.getByRole("listitem").filter({ hasText: title }).boundingBox();

  expect((link?.x ?? 0) + (link?.width ?? 0)).toBeLessThanOrEqual(
    (card?.x ?? 0) + (card?.width ?? 0),
  );
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390);
  await deleteTask(page, title);
});

test("note: save markdown, hostile html stays inert", async ({ page }) => {
  const title = unique("note");
  await openTab(page, "Learning", "Ghi chú");
  await page.getByRole("link", { name: "Viết ghi chú" }).click();

  await page.getByLabel("Tiêu đề").fill(title);
  await page.getByLabel("Nội dung").fill('**đậm** <img src=x onerror="window.__pwned=1">');
  const preview = page.getByRole("region", { name: "Xem trước" });
  await expect(preview.locator("strong")).toHaveText("đậm");
  await page.getByRole("button", { name: "Lưu" }).click();
  await expect(page).toHaveURL(/\/hub\/learning\/notes\/[0-9a-f-]{36}$/);
  await reload(page);

  const article = page.getByRole("article", { name: title });
  await expect(article.locator("strong")).toHaveText("đậm");
  await expect(article.locator("img")).toHaveCount(0);
  expect(await page.evaluate(() => (window as { __pwned?: number }).__pwned)).toBeUndefined();

  await article.getByRole("link", { name: "Sửa" }).click();
  await page.getByRole("button", { name: "Xoá" }).click();
  await expect(page).toHaveURL(/\/hub\/learning\/notes$/);
});

test("two tabs editing one note: the second save is told, not lost", async ({ page, context }) => {
  const title = unique("conflict");
  await openTab(page, "Learning", "Ghi chú");
  await page.getByRole("link", { name: "Viết ghi chú" }).click();
  await page.getByLabel("Tiêu đề").fill(title);
  await page.getByRole("button", { name: "Lưu" }).click();
  await expect(page).toHaveURL(/\/hub\/learning\/notes\/[0-9a-f-]{36}$/);

  await page.getByRole("link", { name: "Sửa", exact: true }).click();
  await expect(page.getByLabel("Tiêu đề")).toHaveValue(title);

  // Same context, so the refresh cookie is shared and the second tab is logged in too.
  const other = await context.newPage();
  await other.goto(page.url());
  await expect(other.getByLabel("Tiêu đề")).toHaveValue(title);

  await page.getByLabel("Nội dung").fill("bản của tab một");
  await page.getByRole("button", { name: "Lưu" }).click();
  await expect(page.getByRole("status")).toHaveText("Đã lưu");

  await other.getByLabel("Nội dung").fill("bản của tab hai");
  await other.getByRole("button", { name: "Lưu" }).click();
  await expect(other.getByRole("alert")).toHaveText("Ghi chú đã được sửa ở nơi khác.");
  await expect(other.getByLabel("Nội dung")).toHaveValue("bản của tab hai");
  await other.getByRole("button", { name: "Xem bản mới" }).click();
  await expect(other.getByLabel("Nội dung")).toHaveValue("bản của tab một");
  await other.close();

  await page.getByRole("button", { name: "Xoá" }).click();
  await expect(page).toHaveURL(/\/hub\/learning\/notes$/);
});

test("document: upload then download gives the same bytes", async ({ page }) => {
  const name = `Báo cáo e2e ${Date.now()}.pdf`;
  const bytes = Buffer.from(Array.from({ length: 4096 }, (_, index) => (index * 7) % 256));
  await openTab(page, "Learning", "Tài liệu");

  await page
    .getByLabel("Chọn tệp")
    .setInputFiles({ name, mimeType: "application/pdf", buffer: bytes });
  await expect(page.getByRole("row", { name: new RegExp(name) })).toBeVisible();

  const [download] = await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("button", { name: `Tải về ${name}` }).click(),
  ]);

  expect(download.suggestedFilename()).toBe(name);
  const { readFile } = await import("node:fs/promises");
  expect(Buffer.compare(await readFile(await download.path()), bytes)).toBe(0);

  await page.getByRole("button", { name: `Xoá ${name}` }).click();
  await expect(page.getByRole("row", { name: new RegExp(name) })).toHaveCount(0);
});
