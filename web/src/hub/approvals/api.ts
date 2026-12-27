import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiFetch } from "../auth/api";
import { ProblemError } from "../auth/problem";
import { isUuid } from "../ids";

export type ApprovalStatus = "pending" | "approved" | "rejected" | "expired";
export type DecisionChannel = "hub" | "telegram";
export type Decision = "approve" | "reject";

export interface Approval {
  id: string;
  kind: string;
  title: string;
  details: Record<string, unknown>;
  status: ApprovalStatus;
  workflow_id: string;
  created_at: string;
  expires_at: string;
  decided_at: string | null;
  decided_via: DecisionChannel | null;
}

export interface HubNotification {
  id: string;
  event: string;
  severity: "info" | "warning" | "critical";
  title: string;
  body: string;
  details: Record<string, unknown>;
  approval_id: string | null;
  created_at: string;
  read_at: string | null;
}

class NotAnId extends Error {}

interface Page<T> {
  items: T[];
  next_cursor: string | null;
}

// Quyết định #3 của P3: poll 30 s, không SSE/WebSocket.
export const POLL_MS = 30_000;
export const NOTIFICATIONS_SHOWN = 20;
export const APPROVALS_SHOWN = 50;
const BASE = "/api/core/v1";

const POLLING = {
  refetchInterval: POLL_MS,
  // Tab ẩn thì không hỏi: đỡ tải cho core và đỡ pin.
  refetchIntervalInBackground: false,
} as const;

async function json<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body) headers.set("Content-Type", "application/json");
  return (await (await apiFetch(path, { ...init, headers })).json()) as T;
}

/** `status` undefined = every status, newest first (the page); "pending" = what waits (the menu). */
export function useApprovals(status?: ApprovalStatus) {
  return useQuery({
    queryKey: ["approvals", status ?? "all"],
    queryFn: async () => {
      const params = new URLSearchParams({ limit: String(APPROVALS_SHOWN) });
      if (status) params.set("status", status);
      return (await json<Page<Approval>>(`${BASE}/approvals?${params}`)).items;
    },
    ...POLLING,
  });
}

export function readApproval(id: string): Promise<Approval> {
  return json<Approval>(`${BASE}/approvals/${id}`);
}

const SERVER_ERROR = 500;
const MAX_RETRIES = 3;

/** One request by its id, which may come from an address someone typed: check it before asking. */
export function useApproval(id: string, enabled: boolean) {
  return useQuery({
    queryKey: ["approvals", "one", id],
    queryFn: () => {
      if (!isUuid(id)) throw new NotAnId();
      return readApproval(id);
    },
    enabled,
    // Hỏi lại chỉ có ích khi server hoặc mạng trục trặc; 404 thì hỏi mấy lần cũng vậy.
    retry: (failures, error) => {
      const final =
        error instanceof NotAnId || (error instanceof ProblemError && error.status < SERVER_ERROR);
      return !final && failures < MAX_RETRIES;
    },
    ...POLLING,
    refetchInterval: ({ state }) => (state.status === "error" ? false : POLL_MS),
  });
}

export function useDecide() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ id, decision }: { id: string; decision: Decision }) =>
      json<Approval>(`${BASE}/approvals/${id}/decision`, {
        method: "POST",
        body: JSON.stringify({ decision }),
      }),
    // Thắng hay thua (409) thì danh sách cũng đã cũ: hỏi lại.
    onSettled: () => client.invalidateQueries({ queryKey: ["approvals"] }),
  });
}

export function useNotifications() {
  return useQuery({
    queryKey: ["notifications"],
    queryFn: async () => {
      const response = await apiFetch(`${BASE}/notifications?limit=${NOTIFICATIONS_SHOWN}`);
      const page = (await response.json()) as Page<HubNotification>;
      return { items: page.items, unread: Number(response.headers.get("X-Unread-Count") ?? 0) };
    },
    ...POLLING,
  });
}

export function useMarkRead() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => apiFetch(`${BASE}/notifications/${id}/read`, { method: "POST" }),
    onSettled: () => client.invalidateQueries({ queryKey: ["notifications"] }),
  });
}
