import { HttpResponse, http } from "msw";
import { afterEach, describe, expect, test, vi } from "vitest";
import { apiFetch, setSessionLostHandler } from "../src/hub/auth/api";
import { getAccessToken, login, logout, logoutAll, refresh } from "../src/hub/auth/session";
import { server } from "./setup";

const ok = (token: string) =>
  HttpResponse.json({ access_token: token, token_type: "Bearer", expires_in: 900 });

function countRequests(path: string) {
  let count = 0;
  server.events.on("request:start", ({ request }) => {
    if (new URL(request.url).pathname === path) count += 1;
  });
  return () => count;
}

afterEach(() => {
  server.events.removeAllListeners();
  vi.unstubAllGlobals();
});

describe("session", () => {
  test("access token is kept only in memory", async () => {
    server.use(http.post("*/api/core/v1/auth/login", () => ok("tok-1")));

    await login("khanh", "pw");

    expect(getAccessToken()).toBe("tok-1");
    expect(localStorage.length).toBe(0);
    expect(sessionStorage.length).toBe(0);
  });

  test("login failure throws the problem detail", async () => {
    server.use(
      http.post("*/api/core/v1/auth/login", () =>
        HttpResponse.json(
          {
            type: "urn:hub:problem:invalid-credentials",
            title: "x",
            status: 401,
            detail: "Invalid username or password",
          },
          { status: 401 },
        ),
      ),
    );

    await expect(login("khanh", "bad")).rejects.toThrow("Invalid username or password");
    expect(getAccessToken()).toBeNull();
  });

  test("logout forgets the token even when the server is unreachable", async () => {
    server.use(
      http.post("*/api/core/v1/auth/login", () => ok("tok-1")),
      http.post("*/api/core/v1/auth/logout", () => HttpResponse.error()),
    );
    await login("khanh", "pw");

    await expect(logout()).rejects.toThrow();

    expect(getAccessToken()).toBeNull();
  });

  test("logout-all sends the bearer token and clears it", async () => {
    let auth: string | null = null;
    server.use(
      http.post("*/api/core/v1/auth/login", () => ok("tok-1")),
      http.post("*/api/core/v1/auth/logout-all", ({ request }) => {
        auth = request.headers.get("Authorization");
        return new HttpResponse(null, { status: 204 });
      }),
    );
    await login("khanh", "pw");

    await logoutAll();

    expect(auth).toBe("Bearer tok-1");
    expect(getAccessToken()).toBeNull();
  });

  test("failed refresh clears the token and reports false", async () => {
    server.use(
      http.post("*/api/core/v1/auth/refresh", () => new HttpResponse(null, { status: 401 })),
    );

    expect(await refresh()).toBe(false);
    expect(getAccessToken()).toBeNull();
  });

  test("a rate-limited refresh waits for Retry-After and tries again", async () => {
    let calls = 0;
    server.use(
      http.post("*/api/core/v1/auth/refresh", () => {
        calls += 1;
        return calls === 1
          ? new HttpResponse(null, { status: 429, headers: { "Retry-After": "1" } })
          : ok("tok-after-wait");
      }),
    );

    expect(await refresh()).toBe(true);

    expect(calls).toBe(2);
    expect(getAccessToken()).toBe("tok-after-wait");
  });

  test("a refresh that stays rate-limited gives up after three tries", async () => {
    let calls = 0;
    server.use(
      http.post("*/api/core/v1/auth/refresh", () => {
        calls += 1;
        return new HttpResponse(null, { status: 429, headers: { "Retry-After": "1" } });
      }),
    );

    expect(await refresh()).toBe(false);

    expect(calls).toBe(3);
  }, 10_000);

  test("concurrent refresh calls share one request", async () => {
    server.use(http.post("*/api/core/v1/auth/refresh", () => ok("tok-2")));
    const calls = countRequests("/api/core/v1/auth/refresh");

    await Promise.all([refresh(), refresh(), refresh()]);

    expect(calls()).toBe(1);
  });

  test("refresh waits for the cross-tab lock", async () => {
    server.use(http.post("*/api/core/v1/auth/refresh", () => ok("tok-3")));
    const calls = countRequests("/api/core/v1/auth/refresh");
    let release: () => void = () => {};
    const held = new Promise<void>((resolve) => {
      release = resolve;
    });
    // A fake lock manager: the callback runs only after another "tab" lets go.
    vi.stubGlobal("navigator", {
      locks: {
        request: async (_name: string, work: () => Promise<unknown>) => {
          await held;
          return work();
        },
      },
    });

    const pending = refresh();
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(calls()).toBe(0);

    release();
    expect(await pending).toBe(true);
    expect(calls()).toBe(1);
  });
});

describe("apiFetch", () => {
  test("two concurrent 401s trigger a single refresh", async () => {
    server.use(
      http.post("*/api/core/v1/auth/login", () => ok("old")),
      http.post("*/api/core/v1/auth/refresh", () => ok("new")),
      http.get("*/api/core/v1/me", ({ request }) =>
        request.headers.get("Authorization") === "Bearer new"
          ? HttpResponse.json({ username: "khanh" })
          : new HttpResponse(null, { status: 401 }),
      ),
    );
    await login("khanh", "pw");
    const calls = countRequests("/api/core/v1/auth/refresh");

    const [a, b] = await Promise.all([apiFetch("/api/core/v1/me"), apiFetch("/api/core/v1/me")]);

    expect(a.status).toBe(200);
    expect(b.status).toBe(200);
    expect(calls()).toBe(1);
  });

  test("failed refresh sends the user to login", async () => {
    const lost = vi.fn();
    setSessionLostHandler(lost);
    server.use(
      http.get("*/api/core/v1/me", () => new HttpResponse(null, { status: 401 })),
      http.post("*/api/core/v1/auth/refresh", () => new HttpResponse(null, { status: 401 })),
    );

    await expect(apiFetch("/api/core/v1/me")).rejects.toMatchObject({ status: 401 });

    expect(lost).toHaveBeenCalledOnce();
  });

  test("non-401 errors become ProblemError without refreshing", async () => {
    server.use(
      http.get("*/api/core/v1/me", () =>
        HttpResponse.json(
          {
            type: "urn:hub:problem:insufficient-scope",
            title: "t",
            status: 403,
            detail: "Scope required: hub:read",
          },
          { status: 403 },
        ),
      ),
    );

    await expect(apiFetch("/api/core/v1/me")).rejects.toMatchObject({
      status: 403,
      slug: "insufficient-scope",
    });
  });

  test("a non-problem error body still gives a status", async () => {
    server.use(http.get("*/api/core/v1/me", () => new HttpResponse("<html>", { status: 502 })));

    await expect(apiFetch("/api/core/v1/me")).rejects.toMatchObject({ status: 502 });
  });
});

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;

describe("request id", () => {
  test("sends a fresh X-Request-Id on every attempt", async () => {
    const seen: (string | null)[] = [];
    const record = (request: Request) => seen.push(request.headers.get("X-Request-Id"));
    server.use(
      http.post("*/api/core/v1/auth/login", ({ request }) => {
        record(request);
        return ok("old");
      }),
      http.post("*/api/core/v1/auth/refresh", ({ request }) => {
        record(request);
        return ok("new");
      }),
      http.get("*/api/core/v1/me", ({ request }) => {
        record(request);
        return request.headers.get("Authorization") === "Bearer new"
          ? HttpResponse.json({ username: "khanh" })
          : new HttpResponse(null, { status: 401 });
      }),
    );

    await login("khanh", "pw");
    await apiFetch("/api/core/v1/me");

    // login, the refused call, the refresh, the retry
    expect(seen).toHaveLength(4);
    for (const id of seen) expect(id).toMatch(UUID);
    expect(new Set(seen).size).toBe(4);
  });

  test("keeps the request id of a problem response", async () => {
    server.use(
      http.get("*/api/core/v1/me", () =>
        HttpResponse.json(
          {
            type: "urn:hub:problem:internal",
            title: "t",
            status: 500,
            detail: "d",
            request_id: "id-from-body",
          },
          { status: 500, headers: { "X-Request-Id": "id-from-header" } },
        ),
      ),
    );

    await expect(apiFetch("/api/core/v1/me")).rejects.toMatchObject({ requestId: "id-from-body" });
  });

  test("falls back to the response header for a non-JSON error", async () => {
    server.use(
      http.get(
        "*/api/core/v1/me",
        () =>
          new HttpResponse("<html>", {
            status: 502,
            headers: { "X-Request-Id": "id-from-header" },
          }),
      ),
    );

    await expect(apiFetch("/api/core/v1/me")).rejects.toMatchObject({
      requestId: "id-from-header",
    });
  });
});
