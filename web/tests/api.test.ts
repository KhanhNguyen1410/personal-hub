import { http } from "msw";
import { afterEach, expect, test, vi } from "vitest";
import { apiFetch } from "../src/hub/auth/api";
import { server } from "./setup";

afterEach(() => {
  vi.restoreAllMocks();
});

test("a request that never gets an answer fails instead of waiting for ever", async () => {
  const soon = AbortSignal.timeout(50);
  const timeout = vi.spyOn(AbortSignal, "timeout").mockReturnValue(soon);
  server.use(http.get("*/api/slow", () => new Promise<never>(() => {})));

  await expect(apiFetch("/api/slow")).rejects.toMatchObject({ name: "TimeoutError" });
  expect(timeout).toHaveBeenCalledWith(30_000);
});
