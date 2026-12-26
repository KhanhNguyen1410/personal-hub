import type { RegistryService } from "./useRegistry";

const HUB_PREFIX = "/hub";

/** Menu paths come from the manifest and include `/hub`; the router's basepath already adds it. */
export function routerPath(path: string): string {
  return path.startsWith(HUB_PREFIX) ? path.slice(HUB_PREFIX.length) || "/" : path;
}

/** The page a service opens on, as the router has it. */
export function menuTarget(service: RegistryService): string {
  return routerPath(service.menu[0]?.path ?? `/hub/${service.name}`);
}

/** Whether `pathname` (as the router has it, without `/hub`) is a page of this service. */
export function ownsPath(service: RegistryService, pathname: string): boolean {
  const roots = [`/${service.name}`, ...service.menu.map((entry) => routerPath(entry.path))];
  // WATCH: so cả dấu "/", nếu không service "dem" nhận nhầm trang của "demo".
  return roots.some((root) => pathname === root || pathname.startsWith(`${root}/`));
}
