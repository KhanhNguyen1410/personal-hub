import { expect, test } from "@playwright/test";
import { loggedIn, requestApproval } from "./support";

test.setTimeout(60_000);

const unique = (name: string) => `e2e-${Date.now()}-${name}`;

function card(page: import("@playwright/test").Page, title: string) {
  return page.getByRole("article", { name: title });
}

test("approve from the Hub: the card leaves the pending state", async ({ page }) => {
  const title = unique("duyet");
  requestApproval(title);
  await loggedIn(page);

  await page
    .getByRole("navigation", { name: "Hub" })
    .getByRole("link", { name: /Auto engine/ })
    .click();
  const item = card(page, title);
  await item.getByRole("button", { name: "Duyệt" }).click();

  await expect(item.getByText("Đã duyệt qua Hub")).toBeVisible();
  await expect(item.getByRole("button")).toHaveCount(0);
});

test("two tabs press at once: one wins, the other says it was handled", async ({ page }) => {
  const title = unique("hai-tab");
  requestApproval(title);
  await loggedIn(page);
  // Same browser context: the second tab gets its session from the refresh cookie.
  const other = await page.context().newPage();
  await page.goto("/hub/approvals");
  await other.goto("/hub/approvals");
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
