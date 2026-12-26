import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createMemoryHistory, RouterProvider } from "@tanstack/react-router";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { HttpResponse, http } from "msw";
import { expect, test } from "vitest";
import { createAppRouter } from "../src/router";
import { CORE, serve } from "./helpers";
import { server } from "./setup";

function renderAt(path: string) {
  const router = createAppRouter(createMemoryHistory({ initialEntries: [path] }));
  render(
    <QueryClientProvider client={new QueryClient()}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
  return router;
}

async function submit(password: string) {
  const user = userEvent.setup();
  await user.type(await screen.findByLabelText("Tên đăng nhập"), "khanh");
  await user.type(screen.getByLabelText("Mật khẩu"), password);
  await user.click(screen.getByRole("button", { name: "Đăng nhập" }));
}

const problem = (slug: string, status: number, detail: string) => ({
  type: `urn:hub:problem:${slug}`,
  title: "t",
  status,
  detail,
});

test("login page shows the problem detail on 401", async () => {
  server.use(
    http.post("*/api/core/v1/auth/login", () =>
      HttpResponse.json(problem("invalid-credentials", 401, "Invalid username or password"), {
        status: 401,
      }),
    ),
  );
  renderAt("/hub/login");

  await submit("wrong");

  expect(await screen.findByRole("alert")).toHaveTextContent("Invalid username or password");
});

test("login page shows retry time on 429", async () => {
  server.use(
    http.post("*/api/core/v1/auth/login", () =>
      HttpResponse.json(problem("login-backoff", 429, "Too many failed login attempts"), {
        status: 429,
        headers: { "Retry-After": "4" },
      }),
    ),
  );
  renderAt("/hub/login");

  await submit("wrong");

  expect(await screen.findByRole("alert")).toHaveTextContent("Thử lại sau 4 giây");
});

test("successful login lands on the core page", async () => {
  server.use(
    http.post("*/api/core/v1/auth/login", () =>
      HttpResponse.json({ access_token: "t", expires_in: 900 }),
    ),
    http.get("*/api/core/v1/registry", () => HttpResponse.json({ services: [] })),
    http.get("*/api/core/v1/me", () =>
      HttpResponse.json({ username: "khanh", scopes: ["hub:read"] }),
    ),
  );
  renderAt("/hub/login");

  await submit("right");

  expect(await screen.findByRole("heading", { name: "Cần bạn quyết định" })).toBeInTheDocument();
});

test("a reload restores the session from the refresh cookie", async () => {
  server.use(
    http.post("*/api/core/v1/auth/refresh", () =>
      HttpResponse.json({ access_token: "t2", expires_in: 900 }),
    ),
    http.get("*/api/core/v1/registry", () => HttpResponse.json({ services: [] })),
    http.get("*/api/core/v1/me", () => HttpResponse.json({ username: "khanh", scopes: [] })),
  );

  renderAt("/hub/core");

  expect(await screen.findByRole("heading", { name: "Cần bạn quyết định" })).toBeInTheDocument();
});

test("without a session the shell redirects to login", async () => {
  server.use(
    http.post("*/api/core/v1/auth/refresh", () => new HttpResponse(null, { status: 401 })),
  );

  const router = renderAt("/hub/core");

  await screen.findByRole("button", { name: "Đăng nhập" });
  expect(router.state.location.pathname).toBe("/login");
});

test("logout returns to the login page", async () => {
  server.use(
    http.post("*/api/core/v1/auth/refresh", () =>
      HttpResponse.json({ access_token: "t2", expires_in: 900 }),
    ),
    http.get("*/api/core/v1/registry", () => HttpResponse.json({ services: [] })),
    http.get("*/api/core/v1/me", () => HttpResponse.json({ username: "khanh", scopes: [] })),
    http.post("*/api/core/v1/auth/logout", () => new HttpResponse(null, { status: 204 })),
  );
  const router = renderAt("/hub/core");

  await userEvent.setup().click(await screen.findByRole("button", { name: "Đăng xuất" }));

  await screen.findByRole("button", { name: "Đăng nhập" });
  expect(router.state.location.pathname).toBe("/login");
});

test("right password without a code reveals the code field and sends both", async () => {
  const bodies: Record<string, unknown>[] = [];
  serve([CORE]);
  server.use(
    http.post("*/api/core/v1/auth/login", async ({ request }) => {
      const body = (await request.json()) as Record<string, unknown>;
      bodies.push(body);
      return body.code
        ? HttpResponse.json({ access_token: "t", expires_in: 900 })
        : HttpResponse.json(problem("mfa-required", 401, "A second factor is required"), {
            status: 401,
          });
    }),
  );
  renderAt("/hub/login");
  expect(await screen.findByLabelText("Mật khẩu")).toBeInTheDocument();
  expect(screen.queryByLabelText(/Mã xác thực/)).not.toBeInTheDocument();

  await submit("right");
  const code = await screen.findByLabelText(/Mã xác thực/);
  expect(code).toHaveFocus();
  // Being asked for the code is the next step, not an error.
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  const user = userEvent.setup();
  await user.type(code, "123456");
  await user.click(screen.getByRole("button", { name: "Đăng nhập" }));

  expect(await screen.findByRole("heading", { name: "Cần bạn quyết định" })).toBeInTheDocument();
  expect(bodies).toEqual([
    { username: "khanh", password: "right" },
    { username: "khanh", password: "right", code: "123456" },
  ]);
});

test("a wrong code is explained, and the code field is emptied for the next one", async () => {
  server.use(
    http.post("*/api/core/v1/auth/login", async ({ request }) => {
      const { code } = (await request.json()) as { code?: string };
      const slug = code ? "invalid-mfa-code" : "mfa-required";
      return HttpResponse.json(problem(slug, 401, "x"), { status: 401 });
    }),
  );
  renderAt("/hub/login");
  await submit("right");
  const user = userEvent.setup();
  await user.type(await screen.findByLabelText(/Mã xác thực/), "000000");

  await user.click(screen.getByRole("button", { name: "Đăng nhập" }));

  expect(await screen.findByRole("alert")).toHaveTextContent("Mã sai hoặc đã dùng");
  expect(screen.getByLabelText(/Mã xác thực/)).toHaveValue("");
});

test("a user without 2FA on a strict server learns what to do", async () => {
  server.use(
    http.post("*/api/core/v1/auth/login", () =>
      HttpResponse.json(problem("mfa-enrollment-required", 403, "x"), { status: 403 }),
    ),
  );
  renderAt("/hub/login");

  await submit("right");

  expect(await screen.findByRole("alert")).toHaveTextContent("enroll-mfa");
});

test("a guest finds the way to the public page, outside the Hub", async () => {
  renderAt("/hub/login");

  expect(await screen.findByRole("heading", { name: "Vào căn cứ" })).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Xem trang giới thiệu" })).toHaveAttribute("href", "/");
});
