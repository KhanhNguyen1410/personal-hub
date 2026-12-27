import { Link } from "@tanstack/react-router";
import { useNow } from "../../hub/time";
import { type Account, useAccount } from "./api";

// Worker đối soát mỗi phút; im lặng quá ngưỡng này thì không thể nói là nó đang chạy.
const SILENT_AFTER_MS = 5 * 60_000;

const LABELS = {
  halted: "Đang dừng giao dịch",
  running: "Bot đang chạy",
  silent: "Bot không phản hồi",
  unknown: "Bot: chưa rõ trạng thái",
} as const;

function stateOf(account: Account, now: number): keyof typeof LABELS {
  if (account.risk.halted) return "halted";
  if (account.snapshot_at === null) return "silent";
  return now - Date.parse(account.snapshot_at) > SILENT_AFTER_MS ? "silent" : "running";
}

/**
 * WATCH: nhãn, không phải công tắc như trong design. "Tắt bot" ở đây là kill switch, và nó đóng mọi vị
 * thế; việc đó chỉ làm ở trang Tài khoản, sau một hộp xác nhận.
 */
export function BotStatus() {
  const { data, isPending, isError } = useAccount();
  const now = useNow();
  if (isPending) return null;
  const state = isError || !data ? "unknown" : stateOf(data, now);
  return (
    <Link to="/trading/account" className="bot-status" data-state={state}>
      {LABELS[state]}
    </Link>
  );
}
