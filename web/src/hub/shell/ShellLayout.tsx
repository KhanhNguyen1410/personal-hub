import { Link, Outlet, useNavigate } from "@tanstack/react-router";
import { useApprovals } from "../approvals/api";
import { logout } from "../auth/session";
import { useMe } from "../auth/useMe";
import { Menu } from "../registry/Menu";
import { Button } from "../ui/Button";
import { HexIcon } from "../ui/HexIcon";
import { Logo } from "../ui/Logo";
import { NotificationBell } from "./NotificationBell";

/** Pages of the Hub itself, not of a service: always there, whatever the registry says. */
function HubMenu() {
  const pending = useApprovals("pending").data?.length ?? 0;
  return (
    <nav aria-label="Hub">
      <ul>
        <li>
          <Link to="/approvals" className="menu-item">
            <HexIcon tone="coral" />
            <span className="menu-item__label">Auto engine</span>
            {pending > 0 && <span className="menu-item__note">{pending} chờ</span>}
          </Link>
        </li>
      </ul>
    </nav>
  );
}

function AccountFoot() {
  const navigate = useNavigate();
  const username = useMe().data?.username;

  async function onLogout() {
    await logout();
    await navigate({ to: "/login" });
  }

  return (
    // biome-ignore lint/a11y/useSemanticElements: a fieldset is for form fields, there are none here.
    <div role="group" aria-label="Tài khoản" className="sidebar__foot">
      <NotificationBell />
      <Link to="/security">Bảo mật</Link>
      <span className="sidebar__user">
        <span className="avatar" aria-hidden="true">
          {username?.charAt(0)}
        </span>
        <span className="sidebar__name">{username}</span>
      </span>
      <Button variant="text" onClick={onLogout}>
        Đăng xuất
      </Button>
    </div>
  );
}

export function ShellLayout() {
  return (
    <div className="shell">
      <aside className="sidebar">
        <Link to="/" className="sidebar__brand" activeProps={{ "aria-current": undefined }}>
          <Logo />
          Personal Hub
        </Link>
        <div className="sidebar__nav">
          <Menu />
          <HubMenu />
        </div>
        <AccountFoot />
      </aside>
      <main>
        <Outlet />
      </main>
    </div>
  );
}
