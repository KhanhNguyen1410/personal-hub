import {
  createRootRoute,
  createRoute,
  createRouter,
  Outlet,
  type RouterHistory,
  redirect,
} from "@tanstack/react-router";
import { EnginePage } from "./hub/approvals/EnginePage";
import { getAccessToken, restoreSession } from "./hub/auth/session";
import { modules } from "./hub/modules";
import { SecurityPage } from "./hub/security/SecurityPage";
import { LoginPage } from "./hub/shell/LoginPage";
import { ModuleMissing } from "./hub/shell/ModuleMissing";
import { ShellLayout } from "./hub/shell/ShellLayout";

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

/** `?approval=<id>`: the request to open. The router reads `?approval=12` as a number. */
const approvalSearch = (search: Record<string, unknown>): { approval?: string } =>
  search.approval === undefined ? {} : { approval: String(search.approval) };

const engineRoute = createRoute({
  getParentRoute: () => shellRoute,
  path: "/engine",
  validateSearch: approvalSearch,
  component: EnginePage,
});

// The page lived here until the redesign, and old links still point to it.
const approvalsRoute = createRoute({
  getParentRoute: () => shellRoute,
  path: "/approvals",
  validateSearch: approvalSearch,
  beforeLoad: ({ search }) => {
    throw redirect({ to: "/engine", search, replace: true });
  },
});

const securityRoute = createRoute({
  getParentRoute: () => shellRoute,
  path: "/security",
  component: SecurityPage,
});

// Any /hub/<x> that no module claimed: the service is in the registry but has no UI yet.
const missingRoute = createRoute({
  getParentRoute: () => shellRoute,
  path: "$",
  component: ModuleMissing,
});

const moduleRoutes = modules.flatMap((module) => module.routes(shellRoute));
const routeTree = rootRoute.addChildren([
  loginRoute,
  shellRoute.addChildren([
    indexRoute,
    engineRoute,
    approvalsRoute,
    securityRoute,
    ...moduleRoutes,
    missingRoute,
  ]),
]);

export function createAppRouter(history?: RouterHistory) {
  return createRouter({ routeTree, basepath: "/hub", history });
}

declare module "@tanstack/react-router" {
  interface Register {
    router: ReturnType<typeof createAppRouter>;
  }
}
