import { Link, Outlet, useNavigate } from "@tanstack/react-router";
import { useApprovals } from "../approvals/api";
import { logout } from "../auth/session";
import { Menu } from "../registry/Menu";
import { NotificationBell } from "./NotificationBell";

/** Pages of the Hub itself, not of a service: always there, whatever the registry says. */
function HubMenu() {
  const pending = useApprovals("pending").data?.length ?? 0;
  return (
    <nav aria-label="Hub">
      <ul>
        <li>
          <Link to="/approvals" className="menu-item">
            Duyệt
            {pending > 0 && <span className="badge">{pending}</span>}
          </Link>
        </li>
        <li>
          <Link to="/security" className="menu-item">
            Bảo mật
          </Link>
        </li>
      </ul>
    </nav>
  );
}

export function ShellLayout() {
  const navigate = useNavigate();

  async function onLogout() {
    await logout();
    await navigate({ to: "/login" });
  }

  return (
    <div className="shell">
      <header>
        <strong>Personal Hub</strong>
        <div className="shell__actions">
          <NotificationBell />
          <button type="button" onClick={onLogout}>
            Đăng xuất
          </button>
        </div>
      </header>
      <aside className="sidebar">
        <HubMenu />
        <Menu />
      </aside>
      <main>
        <Outlet />
      </main>
    </div>
  );
}
