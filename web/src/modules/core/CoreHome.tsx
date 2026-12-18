import { useQuery } from "@tanstack/react-query";
import { apiFetch } from "../../hub/auth/api";

interface Me {
  username: string;
  scopes: string[];
}

export function CoreHome() {
  const me = useQuery({
    queryKey: ["me"],
    queryFn: async () => (await (await apiFetch("/api/core/v1/me")).json()) as Me,
  });
  return (
    <section>
      <h1>Tổng quan</h1>
      {me.data && <p>Xin chào, {me.data.username}.</p>}
    </section>
  );
}
