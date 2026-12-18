import { Outlet, useNavigate } from "@tanstack/react-router";
import { logout } from "../auth/session";
import { Menu } from "../registry/Menu";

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
        <button type="button" onClick={onLogout}>
          Đăng xuất
        </button>
      </header>
      <Menu />
      <main>
        <Outlet />
      </main>
    </div>
  );
}
