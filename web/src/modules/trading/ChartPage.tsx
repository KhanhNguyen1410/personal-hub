import { useMemo, useState } from "react";
import {
  type Account,
  CANDLE_INTERVALS,
  type CandleInterval,
  type Position,
  useAccount,
  useCandles,
  useTrades,
} from "./api";
import { CandleChart } from "./CandleChart";
import { candlePoints, positionLines, priceDecimals, tradeMarkers } from "./chartData";
import { amount, when } from "./format";
import { INTERVAL_LABELS } from "./labels";
import { PaperBadge, SideText } from "./PaperBadge";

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

function PositionSummary({ position, takenAt }: { position: Position; takenAt: string | null }) {
  return (
    <>
      <h2>
        <SideText side={position.side} /> {amount(position.size)} {position.symbol}
      </h2>
      <dl className="figures">
        <div>
          <dt>Giá vào</dt>
          <dd>{amount(position.entry_price)}</dd>
        </div>
        <div>
          <dt>Stop-loss</dt>
          <dd>{amount(position.stop_loss)}</dd>
        </div>
        <div>
          <dt>Take-profit</dt>
          <dd>{amount(position.take_profit)}</dd>
        </div>
        <div>
          <dt>Lãi/lỗ tạm tính (USDT)</dt>
          <dd>{amount(position.unrealized_pnl)}</dd>
        </div>
      </dl>
      {takenAt && <p>Lãi/lỗ tính lúc {when(takenAt)}, chưa trừ phí.</p>}
    </>
  );
}

function PositionPanel({ symbol, account }: { symbol: Pair; account: Account | undefined }) {
  if (!account) return null;
  const position = account.positions.find((p) => p.symbol === symbol);
  if (position) return <PositionSummary position={position} takenAt={account.snapshot_at} />;
  return <p>Chưa có vị thế {symbol}. Bot mở vị thế sau khi bạn duyệt một tín hiệu.</p>;
}

export function ChartPage() {
  const [symbol, setSymbol] = useState<Pair>("BTCUSDT");
  const [frame, setFrame] = useState<CandleInterval>("15");
  const candles = useCandles(symbol, frame);
  const account = useAccount(ACCOUNT_POLL_MS);
  const trades = useTrades({ symbol });

  const loaded = candles.data?.candles;
  const position = account.data?.positions.find((p) => p.symbol === symbol);
  const pages = trades.data?.pages;
  // Giữ nguyên object khi dữ liệu không đổi, để biểu đồ không vẽ lại mỗi lần trang render.
  const drawn = useMemo(() => {
    if (!loaded?.length) return null;
    const points = candlePoints(loaded);
    const listed = pages?.flatMap((page) => page.items) ?? [];
    return {
      points,
      decimals: priceDecimals(loaded),
      lines: positionLines(position),
      markers: tradeMarkers(listed, { symbol, intervalMinutes: Number(frame), points }),
    };
  }, [loaded, position, pages, symbol, frame]);
  const lastPrice = loaded?.at(-1)?.close;

  return (
    <section>
      <div className="page-title">
        <h1>Biểu đồ</h1>
        <PaperBadge />
      </div>
      <div className="chart-bar">
        <Choice legend="Cặp" options={SYMBOLS} value={symbol} onChange={setSymbol} />
        <Choice
          legend="Khung thời gian"
          options={CANDLE_INTERVALS}
          labels={INTERVAL_LABELS}
          value={frame}
          onChange={setFrame}
        />
        {lastPrice && (
          <p className="chart-bar__price">
            <span className="visually-hidden">Giá mới nhất </span>
            {amount(lastPrice)}
          </p>
        )}
      </div>
      {candles.isError && (
        <p role="alert">
          {loaded
            ? "Không lấy được giá mới, biểu đồ bên dưới đã cũ. Đang tự thử lại."
            : "Không lấy được giá từ Bybit. Đang tự thử lại."}
        </p>
      )}
      {candles.isPending && <p role="status">Đang tải nến…</p>}
      {drawn && (
        <CandleChart
          {...drawn}
          seriesKey={`${symbol}-${frame}`}
          label={`Nến ${INTERVAL_LABELS[frame]} của ${symbol}, giá mới nhất ${amount(lastPrice ?? null)}`}
        />
      )}
      {account.isError && (
        <p role="alert">Không cập nhật được vị thế, số liệu vị thế có thể đã cũ.</p>
      )}
      <PositionPanel symbol={symbol} account={account.data} />
      <p className="chart-note">
        Giá công khai của Bybit, giờ Việt Nam. Vị thế và tiền là giả lập.
      </p>
    </section>
  );
}
