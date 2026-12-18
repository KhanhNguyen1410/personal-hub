import { Link } from "@tanstack/react-router";
import { type RegistryService, useRegistry } from "./useRegistry";

const HUB_PREFIX = "/hub";

/** Menu paths come from the manifest and include `/hub`; the router's basepath already adds it. */
function routerPath(path: string): string {
  return path.startsWith(HUB_PREFIX) ? path.slice(HUB_PREFIX.length) || "/" : path;
}

function target(service: RegistryService): string {
  return service.menu[0]?.path ?? `${HUB_PREFIX}/${service.name}`;
}

function MenuItem({ service }: { service: RegistryService }) {
  const down = service.status === "unavailable";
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
