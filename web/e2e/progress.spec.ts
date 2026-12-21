import { expect, test } from "@playwright/test";
import { loggedIn, menuItem } from "./support";

test("menu item Tiến độ opens the progress page with the report link", async ({ page }) => {
  await loggedIn(page);
  // The entry comes from registry.yaml and the manifest the web container serves.
  await expect(menuItem(page, "Tiến độ")).toHaveAttribute("data-status", "available", {
    timeout: 30_000,
  });

  await menuItem(page, "Tiến độ").click();

  const link = page.getByRole("link", { name: "Mở báo cáo" });
  await expect(link).toHaveAttribute("href", /^https:\/\/claude\.ai\/artifact\//);
  await expect(link).toHaveAttribute("target", "_blank");
});
