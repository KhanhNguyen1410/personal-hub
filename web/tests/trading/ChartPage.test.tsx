import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { HttpResponse, http } from "msw";
import { beforeEach, expect, it, vi } from "vitest";
import type { CandleChartProps } from "../../src/modules/trading/CandleChart";
import { renderAt } from "../helpers";
import { server } from "../setup";
import {
  ACCOUNT_URL,
  account,
  CANDLES_URL,
  candle,
  position,
  problem,
  serveAccount,
  TRADES_URL,
  trade,
} from "./support";

const PATH = "/hub/trading/chart";

// jsdom has no canvas: the drawing is replaced, and what the page hands to it is what is checked.
const { drawn } = vi.hoisted(() => ({ drawn: [] as CandleChartProps[] }));
vi.mock("../../src/modules/trading/CandleChart", () => ({
  CandleChart: (props: CandleChartProps) => {
    drawn.push(props);
    return <figure aria-label={props.label} />;
  },
}));

const asked: string[] = [];
const tradesOf: (string | null)[] = [];

function serveChart(initial = account()) {
  serveAccount(initial);
  server.use(
    http.get(TRADES_URL, ({ request }) => {
      tradesOf.push(new URL(request.url).searchParams.get("symbol"));
      return HttpResponse.json({ items: [trade()], next_cursor: null });
    }),
    http.get(CANDLES_URL, ({ request }) => {
      const url = new URL(request.url);
      const symbol = url.searchParams.get("symbol") ?? "";
      const interval = url.searchParams.get("interval") ?? "";
      asked.push(`${symbol} ${interval}`);
      return HttpResponse.json({ symbol, interval, candles: [candle()] });
    }),
  );
}

beforeEach(() => {
  drawn.length = 0;
  asked.length = 0;
  tradesOf.length = 0;
});

it("draws the candles with the levels and the trades of the open position", async () => {
  serveChart(account({ positions: [position()] }));

  renderAt(PATH);

  expect(await screen.findByRole("figure", { name: /BTCUSDT.*97460\.5/ })).toBeInTheDocument();
  expect(await screen.findByText("Long")).toBeInTheDocument();
  expect(screen.getByText("Giả lập")).toBeInTheDocument();
  expect(screen.getByText("96900")).toBeInTheDocument();
  expect(screen.getByText(/Lãi\/lỗ tính lúc/)).toBeInTheDocument();
  await vi.waitFor(() => {
    expect(drawn.at(-1)?.lines.map((line) => line.label)).toEqual(["Vào", "SL", "TP"]);
    expect(drawn.at(-1)?.markers.map((marker) => marker.label)).toEqual(["Mở long", "Đóng long"]);
  });
});

it("asks for the chosen pair and interval, and shows no position of another pair", async () => {
  serveChart(account({ positions: [position()] }));
  renderAt(PATH);
  await screen.findByRole("figure", { name: /BTCUSDT/ });

  await userEvent.click(screen.getByRole("radio", { name: "ETHUSDT" }));
  await userEvent.click(screen.getByRole("radio", { name: "4h" }));

  expect(await screen.findByRole("figure", { name: /4h của ETHUSDT/ })).toBeInTheDocument();
  expect(screen.getByText(/Chưa có vị thế ETHUSDT/)).toBeInTheDocument();
  expect(asked[0]).toBe("BTCUSDT 15");
  expect(asked.at(-1)).toBe("ETHUSDT 240");
  // Only its own trades, or a busy other pair would push them off the first page.
  await vi.waitFor(() => expect(new Set(tradesOf)).toEqual(new Set(["BTCUSDT", "ETHUSDT"])));
});

it("says that candles are loading", async () => {
  serveChart();
  server.use(http.get(CANDLES_URL, () => new Promise<never>(() => undefined)));

  renderAt(PATH);

  expect(await screen.findByText("Đang tải nến…")).toBeInTheDocument();
});

it("says that there are no prices, and still shows the position", async () => {
  serveChart(account({ positions: [position()] }));
  server.use(http.get(CANDLES_URL, () => problem("prices-unavailable", 503)));

  renderAt(PATH);

  expect(await screen.findByRole("alert")).toHaveTextContent("Không lấy được giá từ Bybit");
  expect(await screen.findByText("Long")).toBeInTheDocument();
  expect(screen.queryByRole("figure")).not.toBeInTheDocument();
});

it("says when the position could not be read", async () => {
  serveChart();
  server.use(http.get(ACCOUNT_URL, () => problem("internal-error", 500)));

  renderAt(PATH);

  expect(await screen.findByRole("alert")).toHaveTextContent("Không cập nhật được vị thế");
});
