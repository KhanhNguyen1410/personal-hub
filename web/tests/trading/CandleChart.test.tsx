import { render } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { CandleChart } from "../../src/modules/trading/CandleChart";

const held = vi.hoisted(() => ({ newest: 0, updates: [] as number[] }));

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
    timeScale: () => ({ resetTimeScale: () => {} }),
  };
  return {
    CandlestickSeries: {},
    LineStyle: { Solid: 0, Dashed: 2 },
    createChart: () => chart,
    createSeriesMarkers: () => ({ setMarkers: () => {} }),
  };
});

beforeEach(() => {
  held.newest = 0;
  held.updates = [];
  vi.stubGlobal("matchMedia", () => ({
    matches: false,
    addEventListener: () => {},
    removeEventListener: () => {},
  }));
});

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
    />
  );
}

it("survives an answer that is older than the one before it", () => {
  const { rerender } = render(chart(60, 120, 180));

  rerender(chart(60, 120)); // another node of the exchange, one candle behind
  rerender(chart(60, 120, 180, 240));

  expect(held.updates).toEqual([180, 240]);
});
