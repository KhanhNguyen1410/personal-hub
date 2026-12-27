import { expect, test } from "@playwright/test";
import { loggedIn, requestApproval } from "./support";

test.setTimeout(60_000);

const unique = (name: string) => `e2e-${Date.now()}-${name}`;

function card(page: import("@playwright/test").Page, title: string) {
  return page.getByRole("article", { name: title });
}

function row(page: import("@playwright/test").Page, title: string) {
  return page
    .getByRole("navigation", { name: "Danh sách yêu cầu" })
    .getByRole("link", { name: title });
}

test("approve from the Hub: the card leaves the pending state", async ({ page }) => {
  const title = unique("duyet");
  requestApproval(title);
  await loggedIn(page);

  await page
    .getByRole("navigation", { name: "Hub" })
    .getByRole("link", { name: /Auto engine/ })
    .click();
  await row(page, title).click();
  const item = card(page, title);
  await item.getByRole("button", { name: "Duyệt" }).click();

  await expect(item.getByText("Đã duyệt qua Hub")).toBeVisible();
  await expect(item.getByRole("button")).toHaveCount(0);
  await expect(row(page, title)).toContainText("Đã duyệt");
});

test("two tabs press at once: one wins, the other says it was handled", async ({ page }) => {
  const title = unique("hai-tab");
  const id = requestApproval(title);
  await loggedIn(page);
  // The second tab takes the address the page had before: it must lead to the same request.
  // Same browser context: the second tab gets its session from the refresh cookie.
  const other = await page.context().newPage();
  await page.goto(`/hub/engine?approval=${id}`);
  await other.goto(`/hub/approvals?approval=${id}`);
  const mine = card(page, title).getByRole("button", { name: "Duyệt" });
  const theirs = card(other, title).getByRole("button", { name: "Duyệt" });
  await expect(mine).toBeEnabled();
  await expect(theirs).toBeEnabled();

  await Promise.all([mine.click(), theirs.click()]);

  const outcomes = [card(page, title), card(other, title)].map((item) =>
    item.locator(".approval__outcome"),
  );
  for (const outcome of outcomes) {
    await expect(outcome).toHaveText(/Đã duyệt qua Hub|Đã được xử lý qua Hub/);
  }
  const texts = await Promise.all(outcomes.map((outcome) => outcome.textContent()));
  expect(texts.sort()).toEqual(["Đã duyệt qua Hub", "Đã được xử lý qua Hub"]);
});

test("on a phone: the list, then the request alone, then back", async ({ page }) => {
  const title = unique("dien-thoai");
  requestApproval(title);
  await loggedIn(page);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/hub/engine");
  await expect(card(page, title)).toBeHidden();

  await row(page, title).click();

  await expect(card(page, title).getByRole("button", { name: "Duyệt" })).toBeInViewport();
  await expect(row(page, title)).toBeHidden();
  const overflow = () =>
    page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
  expect(await overflow()).toBe(0);

  await page.getByRole("link", { name: "Tất cả yêu cầu" }).click();

  await expect(row(page, title)).toBeVisible();
  expect(await overflow()).toBe(0);
});

test("a double click on the next request opens it, and decides nothing", async ({ page }) => {
  requestApproval(unique("mot"));
  requestApproval(unique("hai"));
  const sent: string[] = [];
  page.on("request", (request) => {
    if (request.url().endsWith("/decision")) sent.push(request.url());
  });
  await loggedIn(page);
  await page.goto("/hub/core");
  const section = page.getByRole("region", { name: "Cần bạn quyết định" });
  await section.getByRole("button", { name: "Duyệt" }).click();
  await expect(section.getByText("Đã duyệt qua Hub")).toBeVisible();

  await section.getByRole("button", { name: "Xem yêu cầu tiếp theo" }).dblclick();

  // Ready again, so a press that was going to count has counted by now.
  await expect(section.getByRole("button", { name: "Duyệt" })).toBeEnabled();
  expect(sent).toHaveLength(1);
});
