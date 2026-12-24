import { afterEach, expect, test, vi } from "vitest";
import { totp } from "../e2e/totp";

afterEach(() => {
  vi.useRealTimers();
});

// The browser tests log in with these codes, so check them against RFC 6238 appendix B here.
test("codes match the RFC 6238 vectors", () => {
  vi.useFakeTimers();
  // Base32 of the RFC's published test key, "12345678901234567890".
  const rfcSample = "GEZDGNBVGY3TQOJQ".repeat(2);

  vi.setSystemTime(59_000);
  expect(totp(rfcSample)).toBe("287082");
  vi.setSystemTime(1_111_111_109_000);
  expect(totp(rfcSample)).toBe("081804");
});
