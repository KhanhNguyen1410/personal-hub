import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createMemoryHistory, RouterProvider } from "@tanstack/react-router";
import { render } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { createAppRouter } from "../src/router";
import { server } from "./setup";

export interface RegistryService {
  name: string;
  title: string;
  icon?: string;
  order: number;
  status: "available" | "unavailable";
  menu: { label: string; path: string }[];
}

export const CORE: RegistryService = {
  name: "core",
  title: "Tổng quan",
  order: 0,
  status: "available",
  menu: [{ label: "Tổng quan", path: "/hub/core" }],
};
export const DEMO: RegistryService = {
  name: "demo",
  title: "Demo",
  order: 90,
  status: "available",
  menu: [{ label: "Demo", path: "/hub/demo" }],
};

export const LEARNING: RegistryService = {
  name: "learning",
  title: "Learning",
  order: 10,
  status: "available",
  menu: [
    { label: "Bảng việc", path: "/hub/learning/tasks" },
    { label: "Ghi chú", path: "/hub/learning/notes" },
    { label: "Tài liệu", path: "/hub/learning/documents" },
  ],
};

/** A logged-in session (refresh cookie accepted) and a registry the test can change. */
export function serve(initial: RegistryService[]) {
  const state = { services: initial };
  server.use(
    http.post("*/api/core/v1/auth/refresh", () =>
      HttpResponse.json({ access_token: "t", expires_in: 900 }),
    ),
    http.get("*/api/core/v1/me", () =>
      HttpResponse.json({ username: "khanh", scopes: ["hub:read"] }),
    ),
    http.get("*/api/core/v1/registry", () => HttpResponse.json({ services: state.services })),
    // The shell polls these on every page (bell, "Duyệt" count): nothing by default.
    http.get("*/api/core/v1/notifications", () =>
      HttpResponse.json({ items: [], next_cursor: null }, { headers: { "X-Unread-Count": "0" } }),
    ),
    http.get("*/api/core/v1/approvals", () => HttpResponse.json({ items: [], next_cursor: null })),
    // The overview reads these for "Việc hôm nay" and the tiles.
    http.get("*/api/learning/v1/tasks", () => HttpResponse.json({ items: [], next_cursor: null })),
    http.get("*/api/trading/v1/account", () =>
      HttpResponse.json({ positions: [], snapshot_at: null, risk: { halted: false } }),
    ),
  );
  return state;
}

export function renderAt(path: string) {
  const router = createAppRouter(createMemoryHistory({ initialEntries: [path] }));
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
  return router;
}
