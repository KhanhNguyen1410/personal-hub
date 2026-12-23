import { cleanup, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { HttpResponse, http } from "msw";
import { expect, it } from "vitest";
import { CORE, renderAt, serve } from "../helpers";
import { server } from "../setup";
import {
  ACCOUNT_URL,
  account,
  KILL_URL,
  problem,
  RELEASE_URL,
  serveAccount,
  TRADING,
} from "./support";

const PATH = "/hub/trading/account";
const KILL = { name: "Bật kill switch" };
const CONFIRM = { name: "Xác nhận dừng giao dịch" };
const RELEASE = { name: "Bật lại giao dịch" };

it("asks for confirmation before activating the kill switch", async () => {
  const state = serveAccount();
  let calls = 0;
  server.use(
    http.post(KILL_URL, () => {
      calls += 1;
      state.account = account({}, { halted: true, halted_at: "2026-12-22T10:01:00Z" });
      return HttpResponse.json(
        { halted: true, halt_id: "h1", workflow_id: "trading.kill-switch.h1" },
        { status: 202 },
      );
    }),
  );
  renderAt(PATH);

  await userEvent.click(await screen.findByRole("button", KILL));
  expect(calls).toBe(0);
  await userEvent.click(screen.getByRole("button", { name: "Huỷ" }));
  expect(screen.queryByRole("button", CONFIRM)).not.toBeInTheDocument();

  await userEvent.click(screen.getByRole("button", KILL));
  await userEvent.click(screen.getByRole("button", CONFIRM));

  expect(await screen.findByText(/Đang dừng giao dịch/)).toBeInTheDocument();
  expect(screen.getByText(/đã khởi động việc đóng vị thế/)).toBeInTheDocument();
  expect(calls).toBe(1);
});

it("explains a 503 from the kill switch and keeps the button enabled", async () => {
  serveAccount();
  server.use(http.post(KILL_URL, () => problem("kill-switch-not-started", 503)));
  renderAt(PATH);

  await userEvent.click(await screen.findByRole("button", KILL));
  await userEvent.click(screen.getByRole("button", CONFIRM));

  expect(
    await screen.findByText("Đã chặn lệnh mới, đóng vị thế chưa bắt đầu — bấm lại"),
  ).toBeInTheDocument();
  expect(screen.getByRole("button", KILL)).toBeEnabled();
});

it("unlocks the kill button after a 503 even while the account refetch is still pending", async () => {
  const state = serveAccount();
  let loads = 0;
  server.use(
    http.get(ACCOUNT_URL, () => {
      loads += 1;
      // The refetch after the click never answers: the button must not wait for it.
      return loads === 1 ? HttpResponse.json(state.account) : new Promise<never>(() => {});
    }),
    http.post(KILL_URL, () => problem("kill-switch-not-started", 503)),
  );
  renderAt(PATH);

  await userEvent.click(await screen.findByRole("button", KILL));
  await userEvent.click(screen.getByRole("button", CONFIRM));

  expect(
    await screen.findByText("Đã chặn lệnh mới, đóng vị thế chưa bắt đầu — bấm lại"),
  ).toBeInTheDocument();
  expect(screen.getByRole("button", KILL)).toBeEnabled();
});

it("shows release only when halted and explains 409", async () => {
  const state = serveAccount();
  const reasons: [string, RegExp][] = [
    ["not-halted", /Kill switch đang tắt/],
    ["no-snapshot-after-halt", /Chưa có lần đối soát nào sau lúc dừng/],
    ["positions-still-open", /Sàn vẫn còn vị thế mở/],
    ["trades-still-live", /Nhật ký còn lệnh đang đặt, đang mở hoặc không rõ/],
  ];
  renderAt(PATH);
  await screen.findByRole("button", KILL);
  expect(screen.queryByRole("button", RELEASE)).not.toBeInTheDocument();

  state.account = account({}, { halted: true, halted_at: "2026-12-22T10:01:00Z" });
  let slug = "";
  server.use(http.post(RELEASE_URL, () => problem(slug, 409)));
  // A new page load picks up the halt.
  cleanup();
  renderAt(PATH);

  for (const [code, text] of reasons) {
    slug = code;
    await userEvent.click(await screen.findByRole("button", RELEASE));
    expect(await screen.findByText(text)).toBeInTheDocument();
  }
});

it("still offers the kill switch when the account cannot be loaded", async () => {
  serve([CORE, TRADING]);
  server.use(http.get(ACCOUNT_URL, () => problem("internal", 500)));

  renderAt(PATH);

  expect(await screen.findByText("Không tải được tài khoản.")).toBeInTheDocument();
  expect(screen.getByRole("button", KILL)).toBeEnabled();
});

it("shows the request id when the kill switch fails", async () => {
  serveAccount();
  let sent: string | null = null;
  server.use(
    http.post(KILL_URL, ({ request }) => {
      sent = request.headers.get("X-Request-Id");
      return HttpResponse.json(
        {
          type: "urn:hub:problem:kill-switch-not-started",
          title: "t",
          status: 503,
          detail: "d",
          request_id: sent,
        },
        { status: 503 },
      );
    }),
  );
  renderAt(PATH);

  await userEvent.click(await screen.findByRole("button", KILL));
  await userEvent.click(screen.getByRole("button", CONFIRM));

  expect(await screen.findByText(/Mã yêu cầu:/)).toBeInTheDocument();
  expect(sent).toBeTruthy();
  expect(screen.getByText(String(sent))).toBeInTheDocument();
});
