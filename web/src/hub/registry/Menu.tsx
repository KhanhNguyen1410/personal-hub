import { Link } from "@tanstack/react-router";
import { type RegistryService, useRegistry } from "./useRegistry";

const HUB_PREFIX = "/hub";
const MIN_ENTRIES_FOR_SUBMENU = 2;

/** Menu paths come from the manifest and include `/hub`; the router's basepath already adds it. */
function routerPath(path: string): string {
  return path.startsWith(HUB_PREFIX) ? path.slice(HUB_PREFIX.length) || "/" : path;
}

function target(service: RegistryService): string {
  return service.menu[0]?.path ?? `${HUB_PREFIX}/${service.name}`;
}

/** A service with several pages lists them under its title; with one page the title is enough. */
function SubMenu({ service }: { service: RegistryService }) {
  return (
    <ul aria-label={service.title} className="submenu">
      {service.menu.map((entry) => (
        <li key={entry.path}>
          <Link to={routerPath(entry.path) as "/"} className="menu-item menu-item--sub">
            {entry.label}
          </Link>
        </li>
      ))}
    </ul>
  );
}

function MenuItem({ service }: { service: RegistryService }) {
  const down = service.status === "unavailable";
  const hasSubMenu = !down && service.menu.length >= MIN_ENTRIES_FOR_SUBMENU;
  return (
    <li>
      {/* WATCH: `to` là đường dẫn động lấy từ registry nên TypeScript không kiểm được; ép kiểu. */}
      <Link
        to={routerPath(target(service)) as "/"}
        data-status={service.status}
        aria-disabled={down}
        tabIndex={down ? -1 : undefined}
        onClick={(event) => {
          if (down) event.preventDefault();
        }}
        className={down ? "menu-item menu-item--down" : "menu-item"}
      >
        {service.title}
        {down && <span className="badge">unavailable</span>}
      </Link>
      {hasSubMenu && <SubMenu service={service} />}
    </li>
  );
}

export function Menu() {
  const registry = useRegistry();
  if (registry.isError && !registry.data) {
    return <p role="alert">Không tải được menu.</p>;
  }
  return (
    <nav aria-label="Menu">
      <ul>
        {registry.data?.map((service) => (
          <MenuItem key={service.name} service={service} />
        ))}
      </ul>
    </nav>
  );
}
