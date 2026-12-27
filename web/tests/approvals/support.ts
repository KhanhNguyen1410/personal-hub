import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect } from "vitest";
import type { Approval, HubNotification } from "../../src/hub/approvals/api";

export const APPROVAL_ID = "8c4f2a5e-9d7b-4c3a-a1e0-f6b2d3c4e5f6";
export const APPROVALS_URL = "*/api/core/v1/approvals";
export const DECISION_URL = `*/api/core/v1/approvals/${APPROVAL_ID}/decision`;

export function approval(overrides: Partial<Approval> = {}): Approval {
  return {
    id: APPROVAL_ID,
    kind: "learning.reschedule-overdue",
    title: "Dời 2 task quá hạn sang hôm nay",
    details: { date: "2026-12-22", tasks: "Ôn SQL, Đọc docs" },
    status: "pending",
    workflow_id: "learning.morning-plan.manual-20261222T035122Z",
    created_at: "2026-12-22T03:51:23Z",
    expires_at: new Date(Date.now() + 2 * 3600_000).toISOString(),
    decided_at: null,
    decided_via: null,
    ...overrides,
  };
}

export function notification(overrides: Partial<HubNotification> = {}): HubNotification {
  return {
    id: "00000000-0000-4000-8000-0000000000n1",
    event: "approval_requested",
    severity: "info",
    title: "Có yêu cầu cần duyệt",
    body: "Dời 2 task quá hạn sang hôm nay",
    details: {},
    approval_id: APPROVAL_ID,
    created_at: "2026-12-22T03:51:24Z",
    read_at: null,
    ...overrides,
  };
}

/** Press a button of a card, once the card has been on the page long enough to take it. */
export async function press(name: string, card?: HTMLElement): Promise<void> {
  const button = await (card ? within(card) : screen).findByRole("button", { name });
  await waitFor(() => expect(button).not.toHaveAttribute("aria-disabled", "true"));
  await userEvent.setup().click(button);
}
