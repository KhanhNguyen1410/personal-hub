import { Link, useRouterState } from "@tanstack/react-router";
import { modules } from "../modules";
import { HexIcon, type Tone } from "../ui/HexIcon";
import { StateMessage } from "../ui/StateMessage";
import { ownsPath, routerPath } from "./paths";
import { type RegistryService, useRegistry } from "./useRegistry";

function target(service: RegistryService): string {
  return service.menu[0]?.path ?? `/hub/${service.name}`;
}

function toneOf(service: RegistryService): Tone {
  return modules.find((module) => module.name === service.name)?.tone ?? "neutral";
}

function MenuItem({ service, current }: { service: RegistryService; current: boolean }) {
  const down = service.status === "unavailable";
  return (
    <li>
      {/* WATCH: `to` là đường dẫn động lấy từ registry nên TypeScript không kiểm được; ép kiểu. */}
      <Link
        to={routerPath(target(service)) as "/"}
        data-status={service.status}
        aria-disabled={down}
        aria-current={current ? "page" : undefined}
        tabIndex={down ? -1 : undefined}
        onClick={(event) => {
          if (down) event.preventDefault();
        }}
        className={down ? "menu-item menu-item--down" : "menu-item"}
      >
        <HexIcon tone={toneOf(service)} />
        <span className="menu-item__label">{service.title}</span>
        {down && <span className="menu-item__note">Không phản hồi</span>}
      </Link>
    </li>
  );
}

export function Menu() {
  const registry = useRegistry();
  // LEARN: `select` khiến component chỉ render lại khi pathname đổi, không phải mỗi lần router đổi
  // trạng thái (đang tải, search param...). Selector của Redux/Zustand cũng theo ý này.
  const pathname = useRouterState({ select: (state) => state.location.pathname });
  if (registry.isError && !registry.data) {
    return <StateMessage kind="error">Không tải được menu.</StateMessage>;
  }
  return (
    <nav aria-label="Menu">
      <ul>
        {registry.data?.map((service) => (
          <MenuItem key={service.name} service={service} current={ownsPath(service, pathname)} />
        ))}
      </ul>
    </nav>
  );
}
