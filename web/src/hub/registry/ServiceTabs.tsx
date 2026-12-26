import { Link } from "@tanstack/react-router";
import { routerPath } from "./paths";
import { useRegistry } from "./useRegistry";

const MIN_PAGES_FOR_TABS = 2;

/** The pages of one service, as its manifest lists them. Nothing when there is only one. */
export function ServiceTabs({ service: name }: { service: string }) {
  const service = useRegistry().data?.find((entry) => entry.name === name);
  if (!service || service.menu.length < MIN_PAGES_FOR_TABS) return null;
  return (
    <nav aria-label={`Trong ${service.title}`} className="tabs">
      {service.menu.map((entry) => (
        <Link key={entry.path} to={routerPath(entry.path) as "/"}>
          {entry.label}
        </Link>
      ))}
    </nav>
  );
}
