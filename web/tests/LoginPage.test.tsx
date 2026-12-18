import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createMemoryHistory, RouterProvider } from "@tanstack/react-router";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { HttpResponse, http } from "msw";
import { expect, test } from "vitest";
import { createAppRouter } from "../src/router";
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

  expect(await screen.findByText("Xin chào, khanh.")).toBeInTheDocument();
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

  expect(await screen.findByText("Xin chào, khanh.")).toBeInTheDocument();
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
