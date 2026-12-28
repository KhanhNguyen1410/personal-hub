import type { Candle, Position, Side, Trade } from "./api";

// WATCH: chỗ DUY NHẤT đổi giá từ chuỗi sang number, và chỉ để vẽ. Số tiền hiện ra chữ luôn lấy từ
// chuỗi gốc của API.

const MS_PER_SECOND = 1000;
const SECONDS_PER_MINUTE = 60;
// LEARN: thư viện không biết múi giờ, nó in mọi mốc theo UTC. Việt Nam luôn là UTC+7 (không có giờ
// mùa hè) nên cộng 7 giờ vào dữ liệu là đủ, và vạch ngày rơi đúng 0 giờ VN.
const VIETNAM_OFFSET_SECONDS = 7 * 3600;

export interface CandlePoint {
  /** Seconds, shifted so that a UTC clock reads Vietnam time. */
  time: number;
  open: number;
  high: number;
  low: number;
  close: number;
}

export interface PriceLine {
  kind: "entry" | "stop" | "target";
  label: string;
  price: number;
}

export interface TradeMarker {
  kind: "open" | "close";
  side: Side;
  label: string;
  time: number;
}

function chartTime(epochSeconds: number): number {
  return epochSeconds + VIETNAM_OFFSET_SECONDS;
}

function epochSeconds(iso: string): number {
  return Math.floor(Date.parse(iso) / MS_PER_SECOND);
}

/** The candle drawn at `time`, with the strings of the API. */
export function candleAt(candles: Candle[] | undefined, time: number | null): Candle | undefined {
  if (time === null) return undefined;
  return candles?.find((candle) => pointTime(candle) === time);
}

function pointTime(candle: Candle): number {
  return chartTime(epochSeconds(candle.open_at));
}

export function candlePoints(candles: Candle[]): CandlePoint[] {
  return candles.map((candle) => ({
    time: pointTime(candle),
    open: Number(candle.open),
    high: Number(candle.high),
    low: Number(candle.low),
    close: Number(candle.close),
  }));
}

/** How many decimals the price axis needs: as many as the exchange sends. */
export function priceDecimals(candles: Candle[]): number {
  return candles.reduce((most, { close }) => Math.max(most, close.split(".")[1]?.length ?? 0), 0);
}

/** What a position and a signal have in common. */
export type Levels = Pick<Position, "entry_price" | "stop_loss" | "take_profit">;

/** The entry, the stop and the target; a missing level has no line. */
export function levelLines(levels: Levels | undefined): PriceLine[] {
  if (!levels) return [];
  const lines = [
    { kind: "entry", label: "Vào lệnh", price: levels.entry_price },
    { kind: "stop", label: "Cắt lỗ", price: levels.stop_loss },
    { kind: "target", label: "Chốt lời", price: levels.take_profit },
  ] as const;
  return lines.flatMap(({ kind, label, price }) =>
    price === null ? [] : [{ kind, label, price: Number(price) }],
  );
}

interface Window {
  symbol: string;
  intervalMinutes: number;
  points: CandlePoint[];
}

/** Where trades of this pair opened and closed, on the candle that holds the moment. */
export function tradeMarkers(trades: Trade[], window: Window): TradeMarker[] {
  const first = window.points[0]?.time;
  if (first === undefined) return [];
  const length = window.intervalMinutes * SECONDS_PER_MINUTE;
  const candleOf = (at: number) => chartTime(Math.floor(at / length) * length);
  return trades
    .filter((trade) => trade.symbol === window.symbol && trade.entry_price !== null)
    .filter((trade) => trade.status === "open" || trade.status === "closed")
    .flatMap(({ side, opened_at, closed_at }): TradeMarker[] => {
      const name = side === "buy" ? "long" : "short";
      return [
        ...(opened_at
          ? [
              {
                kind: "open" as const,
                side,
                label: `Mở ${name}`,
                time: candleOf(epochSeconds(opened_at)),
              },
            ]
          : []),
        // Chạm SL/TP được ghi giờ cuối phút đã chạm, tức đúng đầu nến sau: lùi 1 giây cho về đúng nến.
        ...(closed_at
          ? [
              {
                kind: "close" as const,
                side,
                label: `Đóng ${name}`,
                time: candleOf(epochSeconds(closed_at) - 1),
              },
            ]
          : []),
      ];
    })
    .filter((marker) => marker.time >= first)
    .sort((a, b) => a.time - b.time);
}
