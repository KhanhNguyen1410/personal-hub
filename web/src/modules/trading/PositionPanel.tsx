import { Section } from "../../hub/ui/Section";
import { StateMessage } from "../../hub/ui/StateMessage";
import type { Account, Position } from "./api";
import { amount, when } from "./format";
import { Money } from "./Money";
import { SideText } from "./PaperBadge";

function PositionLevels({ position, takenAt }: { position: Position; takenAt: string | null }) {
  return (
    <>
      <p className="position__title">
        <SideText side={position.side} /> <span>{amount(position.size)}</span>
      </p>
      <dl className="levels">
        <div>
          <dt>Vào lệnh</dt>
          <dd>{amount(position.entry_price)}</dd>
        </div>
        <div className={position.stop_loss === null ? "position--naked" : undefined}>
          <dt>Cắt lỗ</dt>
          <dd>{position.stop_loss === null ? "Thiếu cắt lỗ" : amount(position.stop_loss)}</dd>
        </div>
        <div>
          <dt>Chốt lời</dt>
          <dd>{amount(position.take_profit)}</dd>
        </div>
        <div>
          <dt>Lãi/lỗ tạm tính (USDT)</dt>
          <dd>
            <Money value={position.unrealized_pnl} />
          </dd>
        </div>
      </dl>
      {takenAt && <p className="chart-note">Lãi/lỗ tính lúc {when(takenAt)}, chưa trừ phí.</p>}
    </>
  );
}

interface PositionPanelProps {
  symbol: string;
  account: Account | undefined;
  failed: boolean;
}

export function PositionPanel({ symbol, account, failed }: PositionPanelProps) {
  const position = account?.positions.find((held) => held.symbol === symbol);
  return (
    <Section title={`Vị thế ${symbol}`}>
      {failed && (
        <StateMessage kind="error">
          Không cập nhật được vị thế, số liệu vị thế có thể đã cũ.
        </StateMessage>
      )}
      {!account && !failed && <StateMessage kind="loading">Đang tải vị thế…</StateMessage>}
      {position && <PositionLevels position={position} takenAt={account?.snapshot_at ?? null} />}
      {account && !position && (
        <StateMessage kind="empty">
          Chưa có vị thế {symbol}. Bot mở vị thế sau khi bạn duyệt một tín hiệu.
        </StateMessage>
      )}
    </Section>
  );
}
