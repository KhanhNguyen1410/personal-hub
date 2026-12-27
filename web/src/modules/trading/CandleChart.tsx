import {
  CandlestickSeries,
  type ChartOptions,
  createChart,
  createSeriesMarkers,
  type DeepPartial,
  type IChartApi,
  type IPriceLine,
  type ISeriesApi,
  type ISeriesMarkersPluginApi,
  LineStyle,
  type SeriesMarker,
  type Time,
  type UTCTimestamp,
} from "lightweight-charts";
import { memo, useEffect, useRef } from "react";
import type { CandlePoint, PriceLine, TradeMarker } from "./chartData";

// Canvas không đọc được biến CSS, nên màu phải chép lại ở đây (xem styles/tokens.css).
const COLORS = {
  text: "#53577f",
  grid: "#e9ebf5",
  axis: "#e3e5f1",
  up: "#0b8f87",
  down: "#e8563f",
  entry: "#1b1f4b",
} as const;

// Room right of the newest candle, or the tags of a fresh position hide it.
const RIGHT_GAP_BARS = 8;

const CHART_OPTIONS: DeepPartial<ChartOptions> = {
  layout: {
    background: { color: "transparent" },
    textColor: COLORS.text,
    fontFamily: "'Be Vietnam Pro', system-ui, sans-serif",
    attributionLogo: true, // the library's licence asks for this link to TradingView
  },
  grid: { vertLines: { visible: false }, horzLines: { color: COLORS.grid } },
  rightPriceScale: { borderColor: COLORS.axis },
};

// Nến tăng rỗng, nến giảm đặc: đọc được mà không cần phân biệt xanh với đỏ.
const CANDLE_OPTIONS = {
  upColor: "transparent",
  borderUpColor: COLORS.up,
  wickUpColor: COLORS.up,
  downColor: COLORS.down,
  borderDownColor: COLORS.down,
  wickDownColor: COLORS.down,
  // Without it the tag of the newest price takes the fill of an up candle: transparent, drawn black.
  priceLineColor: COLORS.text,
};

const LINE_COLOR = { entry: "entry", stop: "down", target: "up" } as const;

function markerShape(marker: TradeMarker): SeriesMarker<Time> {
  const long = marker.side === "buy";
  const base = { time: marker.time as UTCTimestamp, text: marker.label };
  if (marker.kind === "close") {
    return {
      ...base,
      color: COLORS.entry,
      position: long ? "aboveBar" : "belowBar",
      shape: "square",
    };
  }
  return long
    ? { ...base, color: COLORS.up, position: "belowBar", shape: "arrowUp" }
    : { ...base, color: COLORS.down, position: "aboveBar", shape: "arrowDown" };
}

interface Drawn {
  chart: IChartApi;
  series: ISeriesApi<"Candlestick">;
  markers: ISeriesMarkersPluginApi<Time>;
  lines: IPriceLine[];
  /** Which candles the series holds, and the newest one. */
  shows: string;
  lastTime: number;
}

export interface CandleChartProps {
  /** Changes when the candles are of another pair or interval. */
  seriesKey: string;
  points: CandlePoint[];
  decimals: number;
  lines: PriceLine[];
  markers: TradeMarker[];
  label: string;
  /** The `time` of the candle under the pointer or the finger; null when there is none. */
  onHover: (time: number | null) => void;
}

function showCandles(drawn: Drawn, { seriesKey, points }: CandleChartProps) {
  const first = points[0];
  const last = points.at(-1);
  if (!first || !last) return;
  if (drawn.shows === seriesKey && first.time <= drawn.lastTime) {
    // WATCH: `update` giữ nguyên chỗ người xem đang kéo tới; `setData` cho nến mới sẽ làm nhảy.
    for (const point of points) {
      if (point.time >= drawn.lastTime)
        drawn.series.update({ ...point, time: point.time as UTCTimestamp });
    }
  } else {
    drawn.series.setData(points.map((p) => ({ ...p, time: p.time as UTCTimestamp })));
    drawn.chart.timeScale().resetTimeScale();
  }
  // WATCH: sàn có thể trả một lượt cũ hơn lượt trước. Mốc cuối không được lùi: thư viện ném lỗi khi
  // `update` một nến cũ hơn nến cuối nó đang giữ, và cả trang sập theo.
  drawn.lastTime = drawn.shows === seriesKey ? Math.max(drawn.lastTime, last.time) : last.time;
  drawn.shows = seriesKey;
}

function showTrades(drawn: Drawn, { lines, markers }: CandleChartProps) {
  for (const line of drawn.lines) drawn.series.removePriceLine(line);
  drawn.lines = lines.map(({ kind, label, price }) =>
    drawn.series.createPriceLine({
      price,
      title: label,
      color: COLORS[LINE_COLOR[kind]],
      lineWidth: 1,
      lineStyle: kind === "entry" ? LineStyle.Solid : LineStyle.Dashed,
      axisLabelVisible: true,
    }),
  );
  drawn.markers.setMarkers(markers.map(markerShape));
}

/** The only file that touches the chart library; tests replace it, jsdom has no canvas. */
export const CandleChart = memo(function CandleChart(props: CandleChartProps) {
  const box = useRef<HTMLElement>(null);
  const drawnRef = useRef<Drawn | null>(null);
  const latest = useRef(props);
  latest.current = props;

  // LEARN: biểu đồ là object ngoài React: tạo một lần lúc mount, dọn lúc unmount. Dữ liệu mới đi vào
  // bằng effect bên dưới; đưa props vào mảng phụ thuộc ở đây là dựng lại biểu đồ mỗi 5 giây.
  useEffect(() => {
    if (!box.current) return;
    const chart = createChart(box.current, {
      autoSize: true,
      timeScale: {
        timeVisible: true,
        secondsVisible: false,
        rightOffset: RIGHT_GAP_BARS,
        borderColor: COLORS.axis,
      },
      localization: { locale: "vi-VN" },
      ...CHART_OPTIONS,
    });
    const series = chart.addSeries(CandlestickSeries, CANDLE_OPTIONS);
    const markers = createSeriesMarkers<Time>(series, []);
    const drawn: Drawn = { chart, series, markers, lines: [], shows: "", lastTime: 0 };
    drawnRef.current = drawn;
    // WATCH: đọc `onHover` qua ref, vì hàm đăng ký ở đây chỉ một lần và giữ mãi props của lần đầu.
    const report = ({ time }: { time?: Time }) => {
      latest.current.onHover(typeof time === "number" ? time : null);
    };
    chart.subscribeCrosshairMove(report);
    chart.subscribeClick(report); // a tap moves no crosshair

    return () => {
      drawnRef.current = null;
      chart.remove();
    };
  }, []);

  useEffect(() => {
    const drawn = drawnRef.current;
    if (!drawn) return;
    const minMove = 1 / 10 ** props.decimals;
    drawn.series.applyOptions({
      priceFormat: { type: "price", precision: props.decimals, minMove },
    });
    showCandles(drawn, props);
    showTrades(drawn, props);
  }, [props]);

  return <figure ref={box} className="candle-chart" aria-label={props.label} />;
});
