import { Section } from "../../hub/ui/Section";
import { StateMessage } from "../../hub/ui/StateMessage";
import { type Account, type Position, useAccount } from "./api";
import { amount, NONE, percent, when } from "./format";
import { KillSwitchPanel } from "./KillSwitchPanel";
import { Money } from "./Money";
import { SideText } from "./PaperBadge";
import { TradingPage } from "./TradingPage";

const COLUMNS = [
  "Cặp",
  "Chiều",
  "Khối lượng",
  "Vào",
  "Giá hiện tại",
  "Cắt lỗ",
  "Chốt lời",
  "Lãi/lỗ tạm tính",
];
const FIRST_NUMBER = COLUMNS.indexOf("Khối lượng");

/** A positive `day_loss_pct` is a loss (as the risk gate computes it); negative is a gain. */
function lossText(fraction: string | null): string {
  if (fraction === null) return NONE;
  return fraction.startsWith("-")
    ? `0% (đang lãi ${percent(fraction.slice(1))})`
    : percent(fraction);
}

function PositionRow({ position }: { position: Position }) {
  return (
    <tr className={position.stop_loss === null ? "position--naked" : undefined}>
      <td>{position.symbol}</td>
      <td>
        <SideText side={position.side} />
      </td>
      <td className="num">{amount(position.size)}</td>
      <td className="num">{amount(position.entry_price)}</td>
      <td className="num">{amount(position.mark_price)}</td>
      <td className="num">
        {position.stop_loss === null ? <strong>Thiếu cắt lỗ</strong> : amount(position.stop_loss)}
      </td>
      <td className="num">{amount(position.take_profit)}</td>
      <td className="num">
        <Money value={position.unrealized_pnl} />
      </td>
    </tr>
  );
}

function AccountDetails({ account }: { account: Account }) {
  const { risk } = account;
  const dailyLimit = risk.limits.max_daily_loss;
  return (
    <>
      <p className="chart-note">
        Tiền ảo, giá công khai của Bybit.{" "}
        {account.snapshot_at === null
          ? "Chưa có snapshot: số dư và vị thế chưa biết."
          : `Đối soát lúc ${when(account.snapshot_at)}.`}
      </p>
      <dl className="figures">
        <div>
          <dt>Equity</dt>
          <dd>{amount(account.equity)}</dd>
        </div>
        <div>
          <dt>Khả dụng</dt>
          <dd>{amount(account.available)}</dd>
        </div>
        <div>
          <dt>Đã lỗ hôm nay</dt>
          <dd>
            {lossText(risk.day_loss_pct)} / giới hạn {dailyLimit ? percent(dailyLimit) : NONE}
          </dd>
        </div>
        <div>
          <dt>Lệnh hôm nay</dt>
          <dd>
            {risk.trades_today} / {risk.limits.max_trades_per_day ?? NONE}
          </dd>
        </div>
      </dl>
      <Section title="Vị thế">
        <div className="table-scroll">
          <table className="data-table trades trades--wide">
            <thead>
              <tr>
                {COLUMNS.map((column, index) => (
                  <th
                    key={column}
                    scope="col"
                    className={index >= FIRST_NUMBER ? "num" : undefined}
                  >
                    {column}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {account.positions.map((position) => (
                <PositionRow key={`${position.symbol}-${position.side}`} position={position} />
              ))}
            </tbody>
          </table>
        </div>
        {account.snapshot_at !== null && account.positions.length === 0 && (
          <StateMessage kind="empty">Không có vị thế nào.</StateMessage>
        )}
      </Section>
    </>
  );
}

export function AccountPage() {
  const account = useAccount();
  return (
    <TradingPage>
      {account.isError && (
        <StateMessage kind="error">
          {account.data
            ? "Không cập nhật được, số liệu bên dưới đã cũ."
            : "Không tải được tài khoản."}
        </StateMessage>
      )}
      {/* Ngoài nhánh có dữ liệu: API đọc lỗi thì vẫn phải bấm được kill switch. */}
      <KillSwitchPanel
        halted={account.data?.risk.halted ?? false}
        haltedAt={account.data?.risk.halted_at ?? null}
      />
      {account.isPending && <StateMessage kind="loading">Đang tải tài khoản…</StateMessage>}
      {account.data && <AccountDetails account={account.data} />}
    </TradingPage>
  );
}
