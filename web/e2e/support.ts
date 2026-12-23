import { execFileSync } from "node:child_process";
import { expect, type Page } from "@playwright/test";

const USERNAME = process.env.HUB_DEV_USERNAME ?? "khanh";
const PASSWORD = process.env.HUB_DEV_PASSWORD ?? "dev-password-change-me";
const COMPOSE = [
  "compose",
  "--env-file",
  ".env",
  "-f",
  "deploy/compose/compose.yaml",
  "--profile",
  "e2e",
];

const MAX_RATE_LIMIT_WAITS = 3;
const MS_PER_SECOND = 1000;
const RETRY_MARGIN_MS = 500;

export async function login(page: Page, password = PASSWORD): Promise<void> {
  await page.goto("/hub/login");
  await page.getByLabel("Tên đăng nhập").fill(USERNAME);
  await page.getByLabel("Mật khẩu").fill(password);
  const submit = page.getByRole("button", { name: "Đăng nhập" });
  await submit.click();
  // The whole suite shares one IP, and the gateway limits /auth to 30 requests a minute (burst
  // 10). When it says "try again in N seconds", do what a person would: wait, then press again.
  for (let attempt = 0; attempt < MAX_RATE_LIMIT_WAITS; attempt++) {
    const alert = page.getByRole("alert");
    const limited = await alert
      .filter({ hasText: /Thử lại sau \d+ giây/ })
      .waitFor({ timeout: RETRY_MARGIN_MS * 2 })
      .then(() => true)
      .catch(() => false);
    if (!limited) return;
    const seconds = Number(/(\d+) giây/.exec((await alert.textContent()) ?? "")?.[1] ?? 1);
    await page.waitForTimeout(seconds * MS_PER_SECOND + RETRY_MARGIN_MS);
    await submit.click();
  }
}

export async function loggedIn(page: Page): Promise<void> {
  await login(page);
  await expect(page.getByRole("navigation", { name: "Menu" })).toBeVisible();
}

const SESSION_CHECK_MS = 3000;

/**
 * Reload and stay on the same page, even if the refresh that restores the session was refused.
 * WATCH: the whole suite shares one IP, so `/auth/refresh` can answer 429. The SPA waits out
 * `Retry-After` and retries (3 tries); if the limit outlasts that, it drops the session, so log in
 * again (the helper already waits) and go back to where we were.
 */
export async function reload(page: Page): Promise<void> {
  const where = page.url();
  await page.reload();
  const back = await page
    .getByRole("navigation", { name: "Menu" })
    .waitFor({ timeout: SESSION_CHECK_MS })
    .then(() => true)
    .catch(() => false);
  if (back) return;
  await login(page);
  await page.goto(where);
}

export function menuItem(page: Page, name: string) {
  return page.getByRole("navigation", { name: "Menu" }).getByRole("link", { name });
}

/** Docker Compose runs from the repository root, one level above `web/` where Playwright runs. */
function compose(...args: string[]): void {
  execFileSync("docker", [...COMPOSE, ...args], { cwd: "..", stdio: "pipe" });
}

export const stopDemo = () => compose("stop", "demo");
export const startDemo = () => compose("start", "demo");

const APPROVAL_TTL_SECONDS = 300;

/**
 * A pending approval made the way a workflow would, through core's CLI in its container (the e2e
 * stack has no worker). Its wake-up signal finds no workflow; core logs that and carries on.
 */
export function requestApproval(title: string): string {
  const out = execFileSync(
    "docker",
    [
      ...COMPOSE,
      "exec",
      "-T",
      "core",
      "python",
      "-m",
      "core.adapters.cli",
      "request-approval",
      "--title",
      title,
      "--ttl-seconds",
      String(APPROVAL_TTL_SECONDS),
    ],
    { cwd: "..", encoding: "utf-8" },
  );
  const id = /approval ([0-9a-f-]{36})/.exec(out)?.[1];
  if (!id) throw new Error(`no approval id in: ${out}`);
  return id;
}

/** Whether a service of any profile has a running container. */
export function isRunning(service: string): boolean {
  const out = execFileSync(
    "docker",
    [...COMPOSE, "--profile", "*", "ps", "--quiet", "--status", "running", service],
    { cwd: "..", encoding: "utf-8" },
  );
  return out.trim() !== "";
}

export const stopService = (service: string) => compose("--profile", "*", "stop", service);
export const startService = (service: string) =>
  compose("--profile", "*", "up", "--detach", "--wait", "--no-deps", service);
