import { useNavigate } from "@tanstack/react-router";
import { logoutAll } from "../../hub/auth/session";
import { useMe } from "../../hub/auth/useMe";

export function OverviewPage() {
  const navigate = useNavigate();
  const me = useMe();

  async function onLogoutAll() {
    await logoutAll();
    await navigate({ to: "/login" });
  }

  return (
    <section>
      <h1>Tổng quan</h1>
      {me.data && <p>Xin chào, {me.data.username}.</p>}
      <button type="button" onClick={onLogoutAll}>
        Đăng xuất mọi thiết bị
      </button>
    </section>
  );
}
