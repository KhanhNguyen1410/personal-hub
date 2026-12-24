import { expect, test } from "@playwright/test";
import { loggedIn, menuItem, pauseDemo, resumeDemo } from "./support";

// `make e2e-up` starts core with registry.e2e.yaml, which lists the fake `demo` service.
test.afterAll(() => {
  resumeDemo();
});

// The default 30 s test timeout would also have to cover the login and the wait for `available`.
test.setTimeout(75_000);

test("a service that does not answer shows unavailable within 30 s", async ({ page }) => {
  await loggedIn(page);
  // A freshly started demo may still be cached as unavailable for up to 15 s + one poll.
  await expect(menuItem(page, "Demo")).toHaveAttribute("data-status", "available", {
    timeout: 30_000,
  });

  pauseDemo();

  await expect(menuItem(page, "Demo")).toHaveAttribute("data-status", "unavailable", {
    timeout: 30_000,
  });
  await expect(menuItem(page, "Demo")).toHaveAttribute("aria-disabled", "true");
});
