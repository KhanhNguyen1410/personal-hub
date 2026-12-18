import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll } from "vitest";
import { resetSessionForTests } from "../src/hub/auth/session";

// Node's fetch rejects relative URLs; the browser resolves them against the page.
const nativeFetch = globalThis.fetch;
globalThis.fetch = (input, init) =>
  nativeFetch(typeof input === "string" ? new URL(input, window.location.href).href : input, init);

export const server = setupServer();

beforeAll(() => server.listen({ onUnhandledFrame: "error" }));
afterEach(() => {
  server.resetHandlers();
  cleanup();
  resetSessionForTests();
  localStorage.clear();
  sessionStorage.clear();
});
afterAll(() => server.close());
