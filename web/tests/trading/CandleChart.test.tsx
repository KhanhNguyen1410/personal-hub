import { act, render } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { CandleChart } from "../../src/modules/trading/CandleChart";

type Handler = (event: { time?: number }) => void;
const held = vi.hoisted(() => ({
  newest: 0,
  updates: [] as number[],
  created: 0,
  move: null as Handler | null,
  click: null as Handler | null,
}));

// The library as far as this component uses it: like the real one, it refuses an older candle.
vi.mock("lightweight-charts", () => {
  const series = {
    applyOptions: () => {},
    createPriceLine: () => ({}),
    removePriceLine: () => {},
    setData: (points: { time: number }[]) => {
      held.newest = points.at(-1)?.time ?? 0;
    },
    update: ({ time }: { time: number }) => {
      if (time < held.newest) throw new Error("Cannot update oldest data");
      held.newest = time;
      held.updates.push(time);
    },
  };
  const chart = {
    addSeries: () => series,
    applyOptions: () => {},
    remove: () => {},
    subscribeCrosshairMove: (handler: Handler) => {
      held.move = handler;
    },
    subscribeClick: (handler: Handler) => {
      held.click = handler;
    },
    timeScale: () => ({ resetTimeScale: () => {} }),
  };
  return {
    CandlestickSeries: {},
    LineStyle: { Solid: 0, Dashed: 2 },
    createChart: () => {
      held.created += 1;
      return chart;
    },
    createSeriesMarkers: () => ({ setMarkers: () => {} }),
  };
});

beforeEach(() => {
  held.newest = 0;
  held.updates = [];
  held.created = 0;
  vi.stubGlobal("matchMedia", () => ({
    matches: false,
    addEventListener: () => {},
    removeEventListener: () => {},
  }));
});

const onHover = vi.fn();

function chart(...times: number[]) {
  const points = times.map((time) => ({ time, open: 1, high: 1, low: 1, close: 1 }));
  return (
    <CandleChart
      seriesKey="BTCUSDT 1"
      points={points}
      decimals={1}
      lines={[]}
      markers={[]}
      label="x"
      onHover={onHover}
    />
  );
}

it("survives an answer that is older than the one before it", () => {
  const { rerender } = render(chart(60, 120, 180));

  rerender(chart(60, 120)); // another node of the exchange, one candle behind
  rerender(chart(60, 120, 180, 240));

  expect(held.updates).toEqual([180, 240]);
});

it("tells which candle is under the pointer, and that there is none past the last one", () => {
  render(chart(60, 120));

  act(() => held.move?.({ time: 120 }));
  act(() => held.move?.({}));

  expect(onHover.mock.calls).toEqual([[120], [null]]);
});

it("tells which candle was tapped: a finger moves no pointer", () => {
  render(chart(60, 120));
  onHover.mockClear();

  act(() => held.click?.({ time: 60 }));

  expect(onHover).toHaveBeenCalledExactlyOnceWith(60);
});

it("keeps the same chart when new candles arrive", () => {
  const { rerender } = render(chart(60, 120));

  rerender(chart(60, 120, 180));

  expect(held.created).toBe(1);
});
