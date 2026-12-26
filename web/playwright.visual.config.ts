import { defineConfig, devices } from "@playwright/test";

const PORT = 5199;

// Pictures to hold beside docs/design, not a check: `make web-shots`. Needs no stack.
export default defineConfig({
  testDir: "visual",
  fullyParallel: true,
  reporter: [["list"]],
  outputDir: "test-results/visual",
  use: { baseURL: `http://localhost:${PORT}`, locale: "vi-VN", timezoneId: "Asia/Ho_Chi_Minh" },
  webServer: {
    command: `npx vite --port ${PORT} --strictPort`,
    url: `http://localhost:${PORT}/hub/`,
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
});
