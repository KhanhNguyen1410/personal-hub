import {
  createRootRoute,
  createRoute,
  createRouter,
  Outlet,
  type RouterHistory,
  redirect,
} from "@tanstack/react-router";
import { getAccessToken, restoreSession } from "./hub/auth/session";
import { LoginPage } from "./hub/shell/LoginPage";
import { ShellLayout } from "./hub/shell/ShellLayout";
import { CoreHome } from "./modules/core/CoreHome";

const rootRoute = createRootRoute({ component: Outlet });

const loginRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/login",
  component: LoginPage,
});

// Layout route (no path): everything under it needs a session.
const shellRoute = createRoute({
  getParentRoute: () => rootRoute,
  id: "shell",
  component: ShellLayout,
  beforeLoad: async () => {
    // Reload mất token trong bộ nhớ; cookie refresh đưa phiên trở lại trước khi dựng trang.
    if (getAccessToken() || (await restoreSession())) return;
    throw redirect({ to: "/login" });
  },
});

const indexRoute = createRoute({
  getParentRoute: () => shellRoute,
  path: "/",
  beforeLoad: () => {
    throw redirect({ to: "/core" });
  },
});

const coreRoute = createRoute({
  getParentRoute: () => shellRoute,
  path: "/core",
  component: CoreHome,
});

const routeTree = rootRoute.addChildren([
  loginRoute,
  shellRoute.addChildren([indexRoute, coreRoute]),
]);

export function createAppRouter(history?: RouterHistory) {
  return createRouter({ routeTree, basepath: "/hub", history });
}

declare module "@tanstack/react-router" {
  interface Register {
    router: ReturnType<typeof createAppRouter>;
  }
}
