import { useQuery } from "@tanstack/react-query";
import { apiFetch } from "../auth/api";

export type ServiceStatus = "available" | "unavailable";

export interface RegistryService {
  name: string;
  title: string;
  icon: string;
  order: number;
  status: ServiceStatus;
  menu: { label: string; path: string }[];
}

// Cùng với cache 15 s phía core, trễ tối đa để thấy một service chết ≈ 27 s (ADR-006).
export const REGISTRY_POLL_MS = 10_000;

export function useRegistry() {
  return useQuery({
    queryKey: ["registry"],
    queryFn: async () =>
      ((await (await apiFetch("/api/core/v1/registry")).json()) as { services: RegistryService[] })
        .services,
    refetchInterval: REGISTRY_POLL_MS,
    // Tab ẩn thì không hỏi: đỡ tải cho core và đỡ pin.
    refetchIntervalInBackground: false,
  });
}
