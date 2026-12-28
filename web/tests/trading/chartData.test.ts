import { expect, it } from "vitest";
import {
  candleAt,
  candlePoints,
  levelLines,
  priceDecimals,
  tradeMarkers,
} from "../../src/modules/trading/chartData";
import { candle, position, trade } from "./support";

// 2026-12-22T09:00Z is 16:00 in Vietnam; the chart prints the clock of its (UTC) time.
const OPENED = Date.UTC(2026, 11, 22, 16, 0) / 1000;
const QUARTER = 15 * 60;

it("turns decimal strings into points on the Vietnam clock", () => {
  expect(candlePoints([candle({ open: "97450.10" })])).toEqual([
    { time: OPENED, open: 97450.1, high: 97500, low: 97400, close: 97460.5 },
  ]);
});

it("puts the Vietnam midnight on a day boundary of the axis", () => {
  const [point] = candlePoints([candle({ open_at: "2026-12-22T17:00:00Z" })]);

  expect((point?.time ?? 1) % 86_400).toBe(0);
});

it("keeps as many decimals as the exchange sends", () => {
  expect(priceDecimals([candle({ close: "97460" }), candle({ close: "97460.55" })])).toBe(2);
  expect(priceDecimals([])).toBe(0);
});

it("draws the entry, the stop and the target of an open position", () => {
  expect(levelLines(position())).toEqual([
    { kind: "entry", label: "Vào lệnh", price: 97450.5 },
    { kind: "stop", label: "Cắt lỗ", price: 96900 },
    { kind: "target", label: "Chốt lời", price: 98550 },
  ]);
});

it("draws no line for a missing level, and none without a position", () => {
  expect(levelLines(position({ stop_loss: null })).map((line) => line.kind)).toEqual([
    "entry",
    "target",
  ]);
  expect(levelLines(undefined)).toEqual([]);
});

const points = [0, 1, 2, 3, 4].map((n) => ({
  time: OPENED + n * QUARTER,
  open: 1,
  high: 1,
  low: 1,
  close: 1,
}));
const btc15 = { symbol: "BTCUSDT", intervalMinutes: 15, points };

it("marks where a trade opened and closed, on the candle that holds the moment", () => {
  const short = trade({
    side: "sell",
    opened_at: "2026-12-22T09:16:30Z",
    closed_at: "2026-12-22T09:59:59Z",
  });

  expect(tradeMarkers([short], btc15)).toEqual([
    { kind: "open", side: "sell", label: "Mở short", time: OPENED + QUARTER },
    { kind: "close", side: "sell", label: "Đóng short", time: OPENED + 3 * QUARTER },
  ]);
});

it("puts a stop on the candle that touched it, not on the next one", () => {
  // Booked at the end of the minute that touched the level: 09:30:00 belongs to the 09:15 candle.
  const [, close] = tradeMarkers([trade({ closed_at: "2026-12-22T09:30:00Z" })], btc15);

  expect(close?.time).toBe(OPENED + QUARTER);
});

it("orders the markers of several trades by time", () => {
  const later = trade({ status: "open", opened_at: "2026-12-22T09:50:00Z", closed_at: null });
  const earlier = trade({
    opened_at: "2026-12-22T09:01:00Z",
    closed_at: "2026-12-22T09:20:00Z",
  });

  const times = tradeMarkers([later, earlier], btc15).map((marker) => marker.time);

  expect(times).toEqual([OPENED, OPENED + QUARTER, OPENED + 3 * QUARTER]);
});

it("leaves out trades of another pair, without an entry, never opened or before the chart", () => {
  const hidden = [
    trade({ symbol: "ETHUSDT" }),
    trade({ entry_price: null }),
    trade({ status: "failed", closed_at: null }),
    trade({ opened_at: "2026-12-22T08:00:00Z", closed_at: "2026-12-22T08:30:00Z" }),
  ];

  expect(tradeMarkers(hidden, btc15)).toEqual([]);
  expect(tradeMarkers([trade()], { ...btc15, points: [] })).toEqual([]);
});

it("finds the candle drawn at a time, with the strings of the service", () => {
  const candles = [candle(), candle({ open_at: "2026-12-22T09:15:00Z", close: "97470.50" })];
  const [first, second] = candlePoints(candles);

  expect(candleAt(candles, second?.time ?? 0)?.close).toBe("97470.50");
  expect(candleAt(candles, (first?.time ?? 0) + 1)).toBeUndefined();
  expect(candleAt(candles, null)).toBeUndefined();
});
