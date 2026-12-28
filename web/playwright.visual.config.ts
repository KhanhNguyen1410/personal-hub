import { defineConfig, devices } from "@playwright/test";

const PORT = 5199;
const LANDING = "landing.spec.ts";
export const LANDING_URL = "http://localhost:5198";

// Pictures to hold beside docs/design, not a check: `make web-shots`. Needs no stack.
export default defineConfig({
  testDir: "visual",
  fullyParallel: true,
  // Without a graphics card each page keeps several cores busy.
  workers: 4,
  timeout: 60_000,
  reporter: [["list"]],
  outputDir: "test-results/visual",
  use: { baseURL: `http://localhost:${PORT}`, locale: "vi-VN", timezoneId: "Asia/Ho_Chi_Minh" },
  webServer: [
    {
      command: `npx vite --port ${PORT} --strictPort`,
      url: `http://localhost:${PORT}/hub/`,
    },
    // The landing as it is served, not as the dev server puts it together.
    {
      command: "npm run build -w landing && npx vite preview landing --port 5198 --strictPort",
      cwd: "..",
      url: LANDING_URL,
    },
  ],
  projects: [
    { name: "hub", testIgnore: LANDING, use: { ...devices["Desktop Chrome"] } },
    {
      name: "landing",
      testMatch: LANDING,
      use: {
        ...devices["Desktop Chrome"],
        // WebGL drawn by the processor: the machine that takes the pictures may have no graphics card.
        launchOptions: { args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"] },
      },
    },
  ],
});
