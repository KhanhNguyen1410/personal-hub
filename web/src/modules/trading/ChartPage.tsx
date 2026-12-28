import { useMemo, useState } from "react";
import { useNextPending } from "../../hub/approvals/useNextPending";
import { StateMessage } from "../../hub/ui/StateMessage";
import {
  CANDLE_INTERVALS,
  type Candle,
  type CandleInterval,
  useAccount,
  useCandles,
  useTrades,
} from "./api";
import { BotStatus } from "./BotStatus";
import { CandleChart } from "./CandleChart";
import { candleAt, candlePoints, levelLines, priceDecimals, tradeMarkers } from "./chartData";
import { amount, candleTime } from "./format";
import { INTERVAL_LABELS } from "./labels";
import { PositionPanel } from "./PositionPanel";
import { RecentTrades } from "./RecentTrades";
import { SignalPanel } from "./SignalPanel";
import { type Signal, signalOf } from "./signal";
import { TradingPage } from "./TradingPage";

const SYMBOLS = ["BTCUSDT", "ETHUSDT"] as const;
type Pair = (typeof SYMBOLS)[number];
const ACCOUNT_POLL_MS = 15_000;

function Choice<T extends string>(props: {
  legend: string;
  options: readonly T[];
  labels?: Record<T, string>;
  value: T;
  onChange: (value: T) => void;
}) {
  return (
    <fieldset className="choice">
      <legend className="visually-hidden">{props.legend}</legend>
      {props.options.map((option) => (
        <label key={option}>
          <input
            type="radio"
            name={props.legend}
            checked={option === props.value}
            onChange={() => props.onChange(option)}
          />
          <span className="choice__text">{props.labels?.[option] ?? option}</span>
        </label>
      ))}
    </fieldset>
  );
}

function candleText(candle: Candle | undefined): string {
  if (!candle) return "Chọn một nến để xem giá";
  const { open_at, open, high, low, close } = candle;
  return `${candleTime(open_at)}: mở ${amount(open)}, cao ${amount(high)}, thấp ${amount(low)}, đóng ${amount(close)}`;
}

function ChartLegend() {
  return (
    <div className="chart-legend">
      <span>
        <i className="candle-key candle-key--up" aria-hidden="true" />
        Nến tăng
      </span>
      <span>
        <i className="candle-key candle-key--down" aria-hidden="true" />
        Nến giảm
      </span>
      <span>Giá công khai của Bybit, giờ Việt Nam. Vị thế và tiền là giả lập.</span>
    </div>
  );
}

interface PanelProps {
  symbol: Pair;
  frame: CandleInterval;
  signal: Signal | null;
}

function ChartPanel({ symbol, frame, signal }: PanelProps) {
  const candles = useCandles(symbol, frame);
  const account = useAccount(ACCOUNT_POLL_MS);
  const trades = useTrades({ symbol });
  // Chỉ nhớ GIỜ của nến, không nhớ cả nến: nến cuối còn chạy, và dòng chữ phải chạy theo nó.
  const [hovered, setHovered] = useState<number | null>(null);

  const loaded = candles.data?.candles;
  const position = account.data?.positions.find((p) => p.symbol === symbol);
  const pages = trades.data?.pages;
  // LEARN: di chuột đổi `hovered`, nên trang render lại; `useMemo` giữ nguyên object, `memo` ở
  // CandleChart thấy props y như cũ và bỏ qua. Thiếu một trong hai thì mỗi pixel chuột là một lần vẽ.
  const drawn = useMemo(() => {
    if (!loaded?.length) return null;
    const points = candlePoints(loaded);
    const listed = pages?.flatMap((page) => page.items) ?? [];
    return {
      points,
      decimals: priceDecimals(loaded),
      lines: levelLines(position ?? signal ?? undefined),
      markers: tradeMarkers(listed, { symbol, intervalMinutes: Number(frame), points }),
    };
  }, [loaded, position, pages, signal, symbol, frame]);
  const lastPrice = loaded?.at(-1)?.close;

  return (
    <section className="chart" aria-label={`Biểu đồ ${symbol}`}>
      <div className="chart__head">
        <div>
          <h2>
            {symbol}, nến {INTERVAL_LABELS[frame]}
          </h2>
          {lastPrice && (
            <p className="chart__price">
              <span className="visually-hidden">Giá mới nhất </span>
              {amount(lastPrice)}
            </p>
          )}
        </div>
        {drawn && <p className="chart__candle">{candleText(candleAt(loaded, hovered))}</p>}
      </div>
      {candles.isError && (
        <StateMessage kind="error">
          {loaded
            ? "Không lấy được giá mới, biểu đồ bên dưới đã cũ. Đang tự thử lại."
            : "Không lấy được giá từ Bybit. Đang tự thử lại."}
        </StateMessage>
      )}
      {candles.isPending && <StateMessage kind="loading">Đang tải nến…</StateMessage>}
      {loaded?.length === 0 && <StateMessage kind="empty">Sàn chưa có nến nào.</StateMessage>}
      {drawn && (
        <CandleChart
          {...drawn}
          seriesKey={`${symbol}-${frame}`}
          label={`Nến ${INTERVAL_LABELS[frame]} của ${symbol}, giá mới nhất ${amount(lastPrice ?? null)}`}
          onHover={setHovered}
        />
      )}
      <ChartLegend />
    </section>
  );
}

export function ChartPage() {
  const [symbol, setSymbol] = useState<Pair>("BTCUSDT");
  const [frame, setFrame] = useState<CandleInterval>("15");
  const account = useAccount(ACCOUNT_POLL_MS);
  const trades = useTrades({ symbol });
  // One choice for the card and the chart: the lines are always those of the signal on the card.
  const next = useNextPending((approval) => signalOf(approval)?.symbol === symbol);
  const waiting = next.settled ? null : next.shown;
  const signal = useMemo(() => waiting && signalOf(waiting), [waiting]);

  return (
    <TradingPage actions={<BotStatus />}>
      <div className="chart-bar">
        <Choice legend="Cặp" options={SYMBOLS} value={symbol} onChange={setSymbol} />
        <Choice
          legend="Khung thời gian"
          options={CANDLE_INTERVALS}
          labels={INTERVAL_LABELS}
          value={frame}
          onChange={setFrame}
        />
      </div>
      <div className="chart-layout">
        <ChartPanel symbol={symbol} frame={frame} signal={signal} />
        <div className="chart-aside">
          <SignalPanel symbol={symbol} next={next} />
          <PositionPanel symbol={symbol} account={account.data} failed={account.isError} />
        </div>
      </div>
      <RecentTrades
        symbol={symbol}
        trades={trades.data?.pages.flatMap((page) => page.items)}
        failed={trades.isError}
      />
    </TradingPage>
  );
}
