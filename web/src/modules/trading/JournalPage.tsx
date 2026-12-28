import { Fragment, useState } from "react";
import { Button } from "../../hub/ui/Button";
import { StateMessage } from "../../hub/ui/StateMessage";
import { type Trade, type TradeStatus, useTrade, useTrades } from "./api";
import { BotStatus } from "./BotStatus";
import { amount, when } from "./format";
import { EVENT_LABELS, STATUS_LABELS } from "./labels";
import { Money } from "./Money";
import { SideText } from "./PaperBadge";
import { TradingPage } from "./TradingPage";

const COLUMNS = [
  "Thời gian",
  "Cặp",
  "Chiều",
  "Chiến lược",
  "Trạng thái",
  "Vào",
  "Cắt lỗ",
  "Chốt lời",
  // PnL ghi vào nhật ký đã trừ phí hai chiều; phí không tách riêng (fees luôn null).
  "Lãi/lỗ ròng (đã trừ phí)",
];
const FIRST_NUMBER = COLUMNS.indexOf("Vào");

function detailText(detail: Record<string, unknown>): string {
  return Object.entries(detail)
    .map(([key, value]) => `${key}: ${String(value)}`)
    .join(", ");
}

function TradeEvents({ id }: { id: string }) {
  const trade = useTrade(id);
  if (trade.isError && !trade.data) {
    return <StateMessage kind="error">Không tải được chi tiết lệnh.</StateMessage>;
  }
  if (!trade.data) return <StateMessage kind="loading">Đang tải…</StateMessage>;
  const { qty, leverage, fees, client_order_id, reject_reason, events } = trade.data;
  return (
    <>
      <p>
        Khối lượng {amount(qty)}, đòn bẩy {leverage ?? "—"}, phí{" "}
        {fees === null ? "đã trừ trong lãi/lỗ" : amount(fees)}, mã lệnh {client_order_id ?? "—"}
      </p>
      {reject_reason && <p>Lý do: {reject_reason}</p>}
      <ol className="trade-events" aria-label="Các bước của lệnh">
        {events.map((event) => (
          <li key={`${event.at}-${event.kind}-${detailText(event.detail)}`}>
            <time dateTime={event.at}>{when(event.at)}</time>
            <strong>{EVENT_LABELS[event.kind] ?? event.kind}</strong>
            <span>{detailText(event.detail)}</span>
          </li>
        ))}
      </ol>
    </>
  );
}

function TradeRow(props: { trade: Trade; open: boolean; onToggle: () => void }) {
  const { trade, open, onToggle } = props;
  return (
    <Fragment>
      {/* Chuột bấm cả dòng; bàn phím dùng nút ở cột thời gian (nút không có onClick riêng:
          click của nó nổi lên dòng). */}
      <tr
        className={trade.status === "unknown" ? "trade trade--unknown" : "trade"}
        onClick={onToggle}
      >
        <td>
          <button type="button" className="trade__toggle" aria-expanded={open}>
            {when(trade.created_at)}
          </button>
        </td>
        <td>{trade.symbol}</td>
        <td>
          <SideText side={trade.side} />
        </td>
        <td>{trade.strategy}</td>
        <td>{STATUS_LABELS[trade.status]}</td>
        <td className="num">{amount(trade.entry_price)}</td>
        <td className="num">{amount(trade.stop_loss)}</td>
        <td className="num">{amount(trade.take_profit)}</td>
        <td className="num">
          <Money value={trade.realized_pnl} />
        </td>
      </tr>
      {open && (
        <tr>
          <td colSpan={COLUMNS.length}>
            <TradeEvents id={trade.id} />
          </td>
        </tr>
      )}
    </Fragment>
  );
}

export function JournalPage() {
  const [status, setStatus] = useState<TradeStatus | "">("");
  const [openId, setOpenId] = useState<string | null>(null);
  const list = useTrades(status ? { status } : {});
  // WATCH: lệnh `unknown` cũ có thể đã trôi khỏi trang đầu; hỏi riêng để luôn ghim nó lên đầu.
  const unknown = useTrades({ status: "unknown" });
  const listed = list.data?.pages.flatMap((page) => page.items) ?? [];
  const pinned = status ? [] : (unknown.data?.pages.flatMap((page) => page.items) ?? []);
  const rows = status
    ? listed
    : [...pinned, ...listed.filter((trade) => !pinned.some((p) => p.id === trade.id))];

  return (
    <TradingPage actions={<BotStatus />}>
      <label className="journal__filter">
        Trạng thái
        <select value={status} onChange={(e) => setStatus(e.target.value as TradeStatus | "")}>
          <option value="">Tất cả</option>
          {Object.entries(STATUS_LABELS).map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </select>
      </label>
      {(list.isError || unknown.isError) && (
        <StateMessage kind="error">Không tải được nhật ký, số liệu có thể đã cũ.</StateMessage>
      )}
      <div className="table-scroll">
        <table className="data-table trades trades--wide">
          <thead>
            <tr>
              {COLUMNS.map((column, index) => (
                <th key={column} scope="col" className={index >= FIRST_NUMBER ? "num" : undefined}>
                  {column}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((trade) => (
              <TradeRow
                key={trade.id}
                trade={trade}
                open={openId === trade.id}
                onToggle={() => setOpenId(openId === trade.id ? null : trade.id)}
              />
            ))}
          </tbody>
        </table>
      </div>
      {list.isPending && <StateMessage kind="loading">Đang tải nhật ký…</StateMessage>}
      {list.isSuccess && rows.length === 0 && (
        <StateMessage kind="empty">Chưa có lệnh nào.</StateMessage>
      )}
      {list.hasNextPage && (
        <Button disabled={list.isFetchingNextPage} onClick={() => list.fetchNextPage()}>
          Tải thêm
        </Button>
      )}
    </TradingPage>
  );
}
