import { availableParallelism } from "node:os";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// WATCH: Vitest mở một worker cho mỗi nhân, mỗi worker giữ cả một jsdom. Máy 22 nhân mà ít RAM thì
// hết bộ nhớ trước, và test đỏ ngẫu nhiên vì chờ quá một giây.
const MAX_TEST_WORKERS = 6;
// Longer than one patient wait of Testing Library (tests/setup.ts), so that its message is seen.
const TEST_TIMEOUT_MS = 15_000;

// LEARN: base "/hub/" vì SPA phục vụ dưới /hub/ (gateway route PathPrefix(`/hub`)); asset cũng
// phải nằm dưới tiền tố đó.
export default defineConfig({
  base: "/hub/",
  plugins: [react()],
  // WATCH: mặc định Vite nhúng file dưới 4 KB thành `data:`, mà CSP của Hub chặn phông dạng đó.
  build: { assetsInlineLimit: 0 },
  server: {
    // Dev: gọi API qua gateway đang chạy; cert tự ký nên không verify.
    proxy: { "/api": { target: "https://localhost:8443", secure: false } },
  },
  test: {
    environment: "jsdom",
    globals: true,
    maxWorkers: Math.min(MAX_TEST_WORKERS, availableParallelism()),
    setupFiles: ["tests/setup.ts"],
    testTimeout: TEST_TIMEOUT_MS,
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
