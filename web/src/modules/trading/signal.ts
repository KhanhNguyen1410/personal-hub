import type { Approval } from "../../hub/approvals/api";
import { byDeadline } from "../../hub/approvals/useNextPending";
import type { Side } from "./api";
import type { Levels } from "./chartData";

// `APPROVAL_KIND` and `_approval_spec` in services/trading/.../temporal/workflows.py.
const SIGNAL_KIND = "trading.entry";

export interface Signal extends Levels {
  symbol: string;
  side: Side;
  strategy: string;
  qty: string;
  risk: string;
}

/**
 * The trade a request asks for, or null when it is no signal or lacks a number.
 * LEARN: `details` là JSON tự do (`Record<string, unknown>`). Kiểm kiểu ở đúng một chỗ này rồi trả ra
 * object có kiểu, thay vì ép `as string` rải rác. Thiếu số thì không cho duyệt ở đây; yêu cầu vẫn nằm
 * trong Auto engine. JAVA≈: map JsonNode sang DTO ngay ở biên.
 */
export function signalOf({ kind, details }: Approval): Signal | null {
  if (kind !== SIGNAL_KIND) return null;
  const { symbol, side, strategy, entry, stop_loss, take_profit, qty, risk } = details;
  const texts = [symbol, strategy, entry, stop_loss, take_profit, qty, risk];
  if (!texts.every((value) => typeof value === "string")) return null;
  if (side !== "buy" && side !== "sell") return null;
  return {
    symbol: String(symbol),
    side,
    strategy: String(strategy),
    entry_price: String(entry),
    stop_loss: String(stop_loss),
    take_profit: String(take_profit),
    qty: String(qty),
    risk: String(risk),
  };
}

/** The signal of this pair that expires first. */
export function firstSignal(approvals: Approval[] | undefined, symbol: string): Signal | undefined {
  return (
    [...(approvals ?? [])]
      .sort(byDeadline)
      .map(signalOf)
      .find((signal) => signal?.symbol === symbol) ?? undefined
  );
}
