import { execFileSync, spawn } from "node:child_process";
import { expect, type Page } from "@playwright/test";
import { totp } from "./totp";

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
  await submitLogin(page, USERNAME, password);
}

export async function submitLogin(page: Page, username: string, password: string): Promise<void> {
  await page.goto("/hub/login");
  await page.getByLabel("Tên đăng nhập").fill(username);
  await page.getByLabel("Mật khẩu").fill(password);
  await pressLogin(page);
}

/** The second step of the login: a one-time code or a recovery code. */
export async function submitCode(page: Page, code: string): Promise<void> {
  const fill = () => page.getByLabel(/Mã xác thực/).fill(code);
  await fill();
  await pressLogin(page, fill);
}

/** `refill` types again what the page clears after a refusal: an empty field is never sent. */
async function pressLogin(page: Page, refill?: () => Promise<void>): Promise<void> {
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
    await refill?.();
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

/** A page of one service: the sidebar opens the service, a tab opens the page. */
export async function openTab(page: Page, service: string, tab: string): Promise<void> {
  await menuItem(page, service).click();
  await page
    .getByRole("navigation", { name: `Trong ${service}` })
    .getByRole("link", { name: tab })
    .click();
}

/** Docker Compose runs from the repository root, one level above `web/` where Playwright runs. */
function compose(...args: string[]): void {
  execFileSync("docker", [...COMPOSE, ...args], { cwd: "..", stdio: "pipe" });
}

/**
 * Paused, not stopped: nothing answers either way, but stopping and starting takes a network card of
 * the machine away and brings one back. Chrome then cancels whatever it is loading, also in the next
 * test (ERR_NETWORK_CHANGED, seen on GitHub).
 */
export const pauseDemo = () => compose("pause", "demo");

/** Also fine when the test failed before it paused anything. */
export function resumeDemo(): void {
  if (hasContainer("demo", "paused")) compose("unpause", "demo");
}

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

/** Whether a service of any profile has a container in this state. */
function hasContainer(service: string, status: "running" | "paused"): boolean {
  const out = execFileSync(
    "docker",
    [...COMPOSE, "--profile", "*", "ps", "--quiet", "--status", status, service],
    { cwd: "..", encoding: "utf-8" },
  );
  return out.trim() !== "";
}

export const isRunning = (service: string) => hasContainer(service, "running");
export const stopService = (service: string) => compose("--profile", "*", "stop", service);
export const startService = (service: string) =>
  compose("--profile", "*", "up", "--detach", "--wait", "--no-deps", service);

const CORE_CLI = ["exec", "-T", "core", "python", "-m", "core.adapters.cli"];

export function createUser(username: string, password: string): void {
  const args = ["create-user", "--username", username, "--password-stdin", "--scope", "hub:read"];
  execFileSync("docker", [...COMPOSE, ...CORE_CLI, ...args], { cwd: "..", input: `${password}\n` });
}

/** Remove the user's 2FA device; fine if there is none. */
export function resetMfa(username: string): void {
  try {
    compose(...CORE_CLI, "reset-mfa", "--username", username);
  } catch (error) {
    if (!String((error as { stderr?: Buffer }).stderr).includes("has no device")) throw error;
  }
}

/** Run `enroll-mfa` as a person would: read the printed key, type the code, note the codes. */
export function enrollMfa(username: string): Promise<{ secret: string; recoveryCodes: string[] }> {
  return new Promise((resolve, reject) => {
    const args = [...COMPOSE, ...CORE_CLI, "enroll-mfa", "--username", username];
    const child = spawn("docker", args, { cwd: ".." });
    let output = "";
    let errors = "";
    let secret = "";
    child.stdout.on("data", (chunk: Buffer) => {
      output += chunk;
      const key = /type this key: ([A-Z2-7]{32})/.exec(output)?.[1];
      if (key && !secret) {
        secret = key;
        child.stdin.write(`${totp(key)}\n`);
      }
    });
    child.stderr.on("data", (chunk: Buffer) => {
      errors += chunk;
    });
    child.on("error", reject);
    child.on("close", (code) => {
      const recoveryCodes = output.match(/(?:[A-Z2-7]{4}-){3}[A-Z2-7]{4}/g) ?? [];
      if (code === 0) resolve({ secret, recoveryCodes });
      else reject(new Error(`enroll-mfa exited with ${code}: ${errors}`));
    });
  });
}
