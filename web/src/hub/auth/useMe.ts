import { useQuery } from "@tanstack/react-query";
import { apiFetch } from "./api";

export interface Me {
  username: string;
  scopes: string[];
}

export function useMe() {
  return useQuery({
    queryKey: ["me"],
    queryFn: async () => (await (await apiFetch("/api/core/v1/me")).json()) as Me,
  });
}
