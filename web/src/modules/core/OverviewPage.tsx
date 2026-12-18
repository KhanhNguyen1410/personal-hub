import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "@tanstack/react-router";
import { apiFetch } from "../../hub/auth/api";
import { logoutAll } from "../../hub/auth/session";

interface Me {
  username: string;
  scopes: string[];
}

export function OverviewPage() {
  const navigate = useNavigate();
  const me = useQuery({
    queryKey: ["me"],
    queryFn: async () => (await (await apiFetch("/api/core/v1/me")).json()) as Me,
  });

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
