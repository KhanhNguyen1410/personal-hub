import type { Approval } from "./api";
import { byDeadline } from "./useNextPending";

export type RequestState = "waiting" | "approved" | "rejected" | "expired";

/** What the request is now: one past its deadline has expired, even if core has not closed it yet. */
export function stateOf({ status, expires_at }: Approval, now: number): RequestState {
  if (status !== "pending") return status;
  return Date.parse(expires_at) > now ? "waiting" : "expired";
}

/** When it came to that state. */
export function reachedAt(approval: Approval, state: RequestState): string {
  if (state === "waiting") return approval.created_at;
  return approval.decided_at ?? approval.expires_at;
}

/** Those that wait, the nearest deadline first; then the rest, in the order given. */
export function waitingFirst(approvals: Approval[], now: number): Approval[] {
  const waits = (approval: Approval) => stateOf(approval, now) === "waiting";
  return [
    ...approvals.filter(waits).sort(byDeadline),
    ...approvals.filter((approval) => !waits(approval)),
  ];
}
