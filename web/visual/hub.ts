import type { Page, Route } from "@playwright/test";

// The sample data of the design, so that a screenshot can be held beside it. Only the pictures use
// it: nothing under src/ may import this file.

export const WIDTHS = { desktop: { width: 1440, height: 940 }, phone: { width: 390, height: 844 } };
const NOW = new Date("2026-12-26T20:00:00+07:00");

const service = (name: string, title: string, menu: [string, string][]) => ({
  name,
  title,
  icon: "",
  order: 0,
  status: "available",
  menu: menu.map(([label, path]) => ({ label, path: `/hub/${path}` })),
});

const SERVICES = [
  service("core", "Tổng quan", [["Tổng quan", "core"]]),
  service("learning", "Learning", [
    ["Bảng việc", "learning/tasks"],
    ["Ghi chú", "learning/notes"],
    ["Tài liệu", "learning/documents"],
  ]),
  service("trading", "Trading", [
    ["Biểu đồ", "trading/chart"],
    ["Nhật ký lệnh", "trading/journal"],
    ["Tài khoản", "trading/account"],
  ]),
];

const APPROVAL = {
  id: "8c4f2a5e-9d7b-4c3a-a1e0-f6b2d3c4e5f6",
  kind: "learning.reschedule-overdue",
  title: "Dời 2 task quá hạn sang hôm nay",
  details: { date: "2026-12-26", tasks: "Ôn SQL, Đọc docs" },
  status: "pending",
  workflow_id: "sample",
  created_at: "2026-12-26T12:46:00Z",
  expires_at: "2026-12-26T14:46:00Z",
  decided_at: null,
  decided_via: null,
};

const ANSWERS: Record<string, unknown> = {
  "/api/core/v1/auth/refresh": { access_token: "sample", expires_in: 900 },
  "/api/core/v1/me": { username: "khanh", scopes: [] },
  "/api/core/v1/registry": { services: SERVICES },
  "/api/core/v1/approvals": { items: [APPROVAL], next_cursor: null },
};
const ACCOUNT = {
  environment: "paper",
  snapshot_at: "2026-12-26T12:59:00Z",
  equity: "10120.50",
  available: "9000",
  positions: [],
  risk: {
    halted: false,
    halted_at: null,
    day: "2026-12-26",
    day_start_equity: "10100",
    day_loss_pct: "0",
    trades_today: 1,
    limits: {},
  },
};
ANSWERS["/api/trading/v1/account"] = ACCOUNT;
const task = (id: string, title: string, status: string, due_date: string | null) => ({
  id,
  title,
  description: "",
  status,
  due_date,
  version: 1,
  created_at: "2026-12-20T09:00:00Z",
  updated_at: "2026-12-20T09:00:00Z",
});
const TASKS = [
  task("t1", "Đọc lại code xác thực JWT", "doing", "2026-12-24"),
  task("t2", "Viết test cho API gateway", "doing", "2026-12-26"),
  task("t3", "Dựng worker Temporal đầu tiên bằng Python", "doing", null),
  task("t4", "Đọc về retry và idempotency trong workflow", "todo", "2026-12-26"),
];
ANSWERS["/api/core/v1/auth/2fa"] = {
  enabled: true,
  required: true,
  confirmed_at: "2026-12-23T09:00:00Z",
  recovery_codes_left: 7,
};

const NOTHING = { items: [], next_cursor: null };

function answer({ pathname, searchParams }: URL, finished: Set<string>): unknown {
  const moved = /tasks\/(\w+)\/move$/.exec(pathname)?.[1];
  if (moved) {
    finished.add(moved);
    return TASKS.find((item) => item.id === moved);
  }
  if (pathname === "/api/learning/v1/tasks") {
    const items = TASKS.filter(
      (item) => item.status === searchParams.get("status") && !finished.has(item.id),
    );
    return { items, next_cursor: null };
  }
  return ANSWERS[pathname] ?? NOTHING;
}

/** Freeze the clock and answer the whole API from memory: no stack, the same picture every time. */
export async function sampleHub(page: Page): Promise<void> {
  await page.clock.setFixedTime(NOW);
  const finished = new Set<string>();
  await page.route("**/api/**", (route: Route) => {
    const url = new URL(route.request().url());
    return route.fulfill({ json: answer(url, finished) });
  });
}
