import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// LEARN: base "/hub/" vì SPA phục vụ dưới /hub/ (gateway route PathPrefix(`/hub`)); asset cũng
// phải nằm dưới tiền tố đó.
export default defineConfig({
  base: "/hub/",
  plugins: [react()],
  server: {
    // Dev: gọi API qua gateway đang chạy; cert tự ký nên không verify.
    proxy: { "/api": { target: "https://localhost:8443", secure: false } },
  },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["tests/setup.ts"],
    // e2e/*.spec.ts belong to Playwright, not Vitest.
    include: ["tests/**/*.test.{ts,tsx}"],
    coverage: {
      provider: "v8",
      include: ["src/**/*.{ts,tsx}"],
      exclude: ["src/main.tsx"],
      thresholds: { lines: 70, branches: 70, functions: 70, statements: 70 },
    },
  },
});
