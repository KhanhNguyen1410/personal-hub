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
  task("t5", "So sánh Temporal với cron cho lịch quét dữ liệu", "todo", null),
  task("t6", "Viết playbook Ansible cài Docker lên VPS", "todo", "2027-01-04"),
  task("t7", "Tách schema riêng cho từng service trong PostgreSQL", "done", null),
  task("t8", "Kết nối Telegram để nhận thông báo", "done", "2026-12-20"),
];
const BODY = `Workflow phải cho cùng kết quả mỗi lần chạy lại, vì Temporal phát lại lịch sử để khôi phục trạng thái sau khi worker chết.

### Đặt việc gì vào activity

- Gọi API ra ngoài, ví dụ lấy giá từ sàn
- Đọc và ghi cơ sở dữ liệu
- Bất cứ thứ gì phụ thuộc giờ hệ thống hoặc số ngẫu nhiên

\`\`\`python
@activity.defn
async def fetch_price(symbol: str) -> float:
    return await exchange.last_price(symbol)
\`\`\`

> Nhớ: không gọi \`datetime.now()\` trực tiếp trong workflow.
`;
const note = (id: string, title: string, updated_at: string) => ({
  id,
  title,
  body: BODY,
  version: 1,
  created_at: updated_at,
  updated_at,
});
const NOTES = [
  note("n1", "Workflow và activity trong Temporal", "2026-12-26T12:40:00Z"),
  note("n2", "Retry và idempotency", "2026-12-26T11:05:00Z"),
  note("n3", "Cấu trúc playbook Ansible", "2026-12-25T09:00:00Z"),
  note("n4", "JWT: access token và refresh token", "2026-12-23T09:00:00Z"),
  note("n5", "Mỗi service một schema", "2026-12-21T09:00:00Z"),
];
const file = (id: string, name: string, size_bytes: number, created_at: string) => ({
  id,
  name,
  content_type: "application/pdf",
  size_bytes,
  sha256: "",
  created_at,
});
ANSWERS["/api/learning/v1/tasks/t2"] = TASKS[1];
ANSWERS["/api/learning/v1/notes"] = { items: NOTES, next_cursor: null };
ANSWERS["/api/learning/v1/notes/n1"] = NOTES[0];
ANSWERS["/api/learning/v1/documents"] = {
  items: [
    file("d1", "Temporal trong thực tế.pdf", 2_457_600, "2026-12-26T09:00:00Z"),
    file("d2", "So do he thong.png", 184_320, "2026-12-21T09:00:00Z"),
  ],
  next_cursor: null,
};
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
