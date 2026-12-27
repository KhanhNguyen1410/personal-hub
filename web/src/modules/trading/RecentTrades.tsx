import { Link } from "@tanstack/react-router";
import { Section } from "../../hub/ui/Section";
import { StateMessage } from "../../hub/ui/StateMessage";
import type { Trade } from "./api";
import { amount, when } from "./format";
import { STATUS_LABELS } from "./labels";
import { Money } from "./Money";
import { SideText } from "./PaperBadge";

const SHOWN = 5;

interface RecentTradesProps {
  symbol: string;
  /** Newest first; undefined while they load. */
  trades: Trade[] | undefined;
  failed: boolean;
}

export function RecentTrades({ symbol, trades, failed }: RecentTradesProps) {
  return (
    <Section title={`Lệnh ${symbol} gần đây`} note={<Link to="/trading/journal">Xem nhật ký</Link>}>
      {failed && (
        <StateMessage kind="error">
          {trades ? "Không cập nhật được, các lệnh bên dưới đã cũ." : "Không tải được các lệnh."}
        </StateMessage>
      )}
      {!trades && !failed && <StateMessage kind="loading">Đang tải các lệnh…</StateMessage>}
      {trades?.length === 0 && <StateMessage kind="empty">Chưa có lệnh nào.</StateMessage>}
      {trades && trades.length > 0 && (
        <div className="table-scroll">
          <table className="data-table trades">
            <thead>
              <tr>
                <th scope="col">Thời gian</th>
                <th scope="col">Chiều</th>
                <th scope="col">Chiến lược</th>
                <th scope="col">Trạng thái</th>
                <th scope="col" className="num">
                  Vào
                </th>
                <th scope="col" className="num">
                  Lãi/lỗ (USDT)
                </th>
              </tr>
            </thead>
            <tbody>
              {trades.slice(0, SHOWN).map((trade) => (
                <tr key={trade.id} className={trade.status === "unknown" ? "trade--unknown" : ""}>
                  <th scope="row">{when(trade.created_at)}</th>
                  <td>
                    <SideText side={trade.side} />
                  </td>
                  <td>{trade.strategy}</td>
                  <td>{STATUS_LABELS[trade.status]}</td>
                  <td className="num">{amount(trade.entry_price)}</td>
                  <td className="num">
                    <Money value={trade.realized_pnl} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Section>
  );
}
