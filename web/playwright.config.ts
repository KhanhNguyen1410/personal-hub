import { defineConfig, devices } from "@playwright/test";

// Runs against the real stack: `make e2e-up && make seed-dev-user && make e2e`.
export default defineConfig({
  testDir: "e2e",
  // One worker: the tests share one user, and one of them stops a container.
  workers: 1,
  retries: 0,
  reporter: [["list"]],
  outputDir: "test-results",
  use: {
    baseURL: "https://localhost:8443",
    // Cert tự ký của gateway dev.
    ignoreHTTPSErrors: true,
    trace: "retain-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
});
