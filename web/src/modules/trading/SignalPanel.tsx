import { ApprovalCard } from "../../hub/approvals/ApprovalCard";
import type { NextPending } from "../../hub/approvals/useNextPending";
import { Button } from "../../hub/ui/Button";
import { StaleNote } from "../../hub/ui/Stale";
import { StateMessage } from "../../hub/ui/StateMessage";
import { amount } from "./format";
import { SIDE_LABELS } from "./labels";
import { type Signal, signalOf } from "./signal";

const LABELS = { approve: "Vào lệnh giấy", reject: "Bỏ qua" };

function SignalLevels({ signal }: { signal: Signal }) {
  const rows = [
    ["Vào lệnh", signal.entry_price],
    ["Cắt lỗ", signal.stop_loss],
    ["Chốt lời", signal.take_profit],
    ["Khối lượng", signal.qty],
    ["Rủi ro (USDT)", signal.risk],
  ] as const;
  return (
    <>
      <p>
        Chiến lược <span>{signal.strategy}</span>
      </p>
      <dl className="levels">
        {rows.map(([name, value]) => (
          <div key={name}>
            <dt>{name}</dt>
            <dd>{amount(value)}</dd>
          </div>
        ))}
      </dl>
    </>
  );
}

/** The signal of one pair that waits for a decision. */
export function SignalPanel({ symbol, next }: { symbol: string; next: NextPending }) {
  const signal = next.shown && signalOf(next.shown);

  if (next.isLoading) return <StateMessage kind="loading">Đang tải tín hiệu…</StateMessage>;
  if (next.isUnknown) {
    return <StateMessage kind="error">Không tải được tín hiệu chờ duyệt.</StateMessage>;
  }
  if (!next.shown || !signal) {
    if (next.isStale) return <StaleNote />;
    return <StateMessage kind="empty">Chưa có tín hiệu {symbol} nào chờ bạn.</StateMessage>;
  }
  return (
    <div className="signal">
      {next.isStale && <StaleNote />}
      <ApprovalCard
        key={next.shown.id}
        approval={next.shown}
        title={`Tín hiệu ${SIDE_LABELS[signal.side]} ${symbol}`}
        labels={LABELS}
        gone={next.settled}
      >
        <SignalLevels signal={signal} />
      </ApprovalCard>
      {next.settled && next.others.length > 0 && (
        <Button onClick={next.showNext}>Xem tín hiệu tiếp theo</Button>
      )}
    </div>
  );
}
