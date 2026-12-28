import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { HttpResponse, http } from "msw";
import { beforeEach, expect, it, vi } from "vitest";
import type { CandleChartProps } from "../../src/modules/trading/CandleChart";
import { APPROVALS_URL, approval, DECISION_URL, press } from "../approvals/support";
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
  signal,
  TRADES_URL,
  trade,
} from "./support";

const PATH = "/hub/trading/chart";

// jsdom has no canvas: the drawing is replaced, and what the page hands to it is what is checked.
const { drawn } = vi.hoisted(() => ({ drawn: [] as CandleChartProps[] }));
vi.mock("../../src/modules/trading/CandleChart", async () => {
  const { memo } = await import("react");
  return {
    // `memo`, as the real one: a render that changes none of its props must not reach the drawing.
    CandleChart: memo((props: CandleChartProps) => {
      drawn.push(props);
      return <figure aria-label={props.label} />;
    }),
  };
});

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
  const held = await screen.findByRole("region", { name: "Vị thế BTCUSDT" });
  expect(await within(held).findByText("Long")).toBeInTheDocument();
  expect(screen.getByText("Giả lập")).toBeInTheDocument();
  expect(within(held).getByText("96900")).toBeInTheDocument();
  expect(screen.getByText(/Lãi\/lỗ tính lúc/)).toBeInTheDocument();
  await vi.waitFor(() => {
    expect(drawn.at(-1)?.lines.map((line) => line.label)).toEqual([
      "Vào lệnh",
      "Cắt lỗ",
      "Chốt lời",
    ]);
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
  const held = await screen.findByRole("region", { name: "Vị thế BTCUSDT" });
  expect(await within(held).findByText("Long")).toBeInTheDocument();
  expect(screen.queryByRole("figure")).not.toBeInTheDocument();
});

it("says when the position could not be read", async () => {
  serveChart();
  server.use(http.get(ACCOUNT_URL, () => problem("internal-error", 500)));

  renderAt(PATH);

  expect(await screen.findByRole("alert")).toHaveTextContent("Không cập nhật được vị thế");
});

/** The waiting requests, as the service would list them; a test changes `state.items`. */
function serveSignals(...items: ReturnType<typeof approval>[]) {
  const state = { items, sent: [] as unknown[] };
  server.use(
    http.get(APPROVALS_URL, () => HttpResponse.json({ items: state.items, next_cursor: null })),
    http.post(DECISION_URL, async ({ request }) => {
      state.sent.push(await request.json());
      const decided = { ...state.items[0], status: "approved", decided_via: "hub" };
      state.items = [];
      return HttpResponse.json(decided);
    }),
  );
  return state;
}

const SIGNAL = { name: "Tín hiệu Long BTCUSDT" };

it("shows the levels of a signal exactly as the service wrote them, and draws them", async () => {
  serveChart();
  serveSignals(signal());

  renderAt(PATH);

  const card = await screen.findByRole("article", SIGNAL);
  for (const text of ["96400.5", "95600", "97600", "0.002", "1.601", "rsi_trend"]) {
    expect(within(card).getByText(text)).toBeInTheDocument();
  }
  expect(within(card).getByText(/^Còn /)).toBeInTheDocument();
  await waitFor(() =>
    expect(drawn.at(-1)?.lines.map((line) => line.price)).toEqual([96400.5, 95600, 97600]),
  );
});

it("draws the levels of the position, not of a signal, while one is open", async () => {
  serveChart(account({ positions: [position()] }));
  serveSignals(signal());

  renderAt(PATH);

  await screen.findByRole("article", SIGNAL);
  await waitFor(() => expect(drawn.at(-1)?.lines[0]?.price).toBe(97450.5));
});

it("takes the paper trade once, and says so", async () => {
  serveChart();
  const state = serveSignals(signal());
  renderAt(PATH);
  const card = await screen.findByRole("article", SIGNAL);

  await press("Vào lệnh giấy", card);

  expect(await within(card).findByText("Đã duyệt qua Hub")).toBeInTheDocument();
  expect(within(card).queryByRole("button")).not.toBeInTheDocument();
  expect(state.sent).toEqual([{ decision: "approve" }]);
});

it("skips the signal by rejecting it", async () => {
  serveChart();
  const state = serveSignals(signal());
  renderAt(PATH);
  const card = await screen.findByRole("article", SIGNAL);

  await press("Bỏ qua", card);

  await waitFor(() => expect(state.sent).toEqual([{ decision: "reject" }]));
});

it("keeps a signal of ETH, and requests that are no signal, away from BTC", async () => {
  serveChart();
  serveSignals(signal({ symbol: "ETHUSDT", side: "sell" }), approval({ id: "other" }));
  renderAt(PATH);

  expect(await screen.findByText(/Chưa có tín hiệu BTCUSDT/)).toBeInTheDocument();
  expect(screen.queryByRole("article")).not.toBeInTheDocument();

  await userEvent.click(screen.getByRole("radio", { name: "ETHUSDT" }));

  expect(
    await screen.findByRole("article", { name: "Tín hiệu Short ETHUSDT" }),
  ).toBeInTheDocument();
});

it("offers no button for a request whose levels it cannot read", async () => {
  serveChart();
  serveSignals(signal({ stop_loss: null }));
  renderAt(PATH);

  expect(await screen.findByText(/Chưa có tín hiệu BTCUSDT/)).toBeInTheDocument();
});

it("says that a signal was handled on Telegram, without buttons", async () => {
  serveChart();
  const state = serveSignals(signal());
  server.use(
    http.post(DECISION_URL, () => {
      state.items = [];
      return problem("approval-already-decided", 409);
    }),
    http.get(`${APPROVALS_URL}/:id`, () =>
      HttpResponse.json(signal({}, { status: "approved", decided_via: "telegram" })),
    ),
  );
  renderAt(PATH);
  const card = await screen.findByRole("article", SIGNAL);

  await press("Vào lệnh giấy", card);

  expect(await within(card).findByText("Đã được xử lý qua Telegram")).toBeInTheDocument();
  expect(within(card).queryByRole("button")).not.toBeInTheDocument();
});

it("says that a signal expired while it was on the screen, without buttons", async () => {
  serveChart();
  serveSignals(signal({}, { expires_at: new Date(Date.now() + 1500).toISOString() }));
  renderAt(PATH);
  const card = await screen.findByRole("article", SIGNAL);
  expect(within(card).getAllByRole("button")).toHaveLength(2);

  expect(await within(card).findByText("Đã hết hạn", {}, { timeout: 4000 })).toBeInTheDocument();
  expect(within(card).queryByRole("button")).not.toBeInTheDocument();
});

it("says when the signals could not be read", async () => {
  serveChart();
  server.use(http.get(APPROVALS_URL, () => problem("internal", 500)));

  renderAt(PATH);

  expect(await screen.findByText(/Không tải được tín hiệu/)).toBeInTheDocument();
});

it("reads the candle under the pointer without drawing the chart again", async () => {
  serveChart();
  renderAt(PATH);
  expect(await screen.findByText("Chọn một nến để xem giá")).toBeInTheDocument();
  // The trades and the account draw too: wait for both, or their answer is counted below.
  await screen.findByText(/Chưa có vị thế BTCUSDT/);
  await waitFor(() => expect(drawn.at(-1)?.markers).toHaveLength(2));
  const last = drawn.at(-1) as CandleChartProps;
  const times = drawn.length;

  act(() => last.onHover(last.points[0]?.time ?? 0));

  expect(
    screen.getByText("16:00 22/12: mở 97450, cao 97500, thấp 97400, đóng 97460.5"),
  ).toBeInTheDocument();
  expect(drawn).toHaveLength(times);

  act(() => last.onHover(null));
  expect(screen.getByText("Chọn một nến để xem giá")).toBeInTheDocument();
});

it("says that the chart is old when new prices stop coming", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  try {
    serveChart();
    renderAt(PATH);
    await screen.findByRole("figure", { name: /BTCUSDT/ });
    server.use(http.get(CANDLES_URL, () => problem("prices-unavailable", 503)));

    await act(async () => {
      await vi.advanceTimersByTimeAsync(5_000);
    });

    expect(await screen.findByText(/biểu đồ bên dưới đã cũ/)).toBeInTheDocument();
    expect(screen.getByRole("figure", { name: /BTCUSDT/ })).toBeInTheDocument();
  } finally {
    vi.useRealTimers();
  }
});

it("lists the five newest trades of the pair and leads to the journal", async () => {
  serveChart();
  const many = Array.from({ length: 7 }, (_, n) =>
    trade({ id: `t${n}`, realized_pnl: n === 0 ? "-3.50" : `${n}.25` }),
  );
  server.use(http.get(TRADES_URL, () => HttpResponse.json({ items: many, next_cursor: null })));

  renderAt(PATH);

  const recent = await screen.findByRole("region", { name: "Lệnh BTCUSDT gần đây" });
  expect(await within(recent).findByText("-3.5")).toBeInTheDocument();
  expect(within(recent).getAllByRole("row")).toHaveLength(6); // the header and five trades
  expect(within(recent).getByText("+4.25")).toBeInTheDocument();
  expect(within(recent).getByRole("link", { name: "Xem nhật ký" })).toHaveAttribute(
    "href",
    "/hub/trading/journal",
  );
});

it("draws the levels of the signal on the card, never those of the next one", async () => {
  serveChart();
  const state = serveSignals(signal());
  const next = signal(
    { entry: "90000" },
    { id: "next", expires_at: new Date(Date.now() + 3 * 3600_000).toISOString() },
  );
  server.use(
    http.post(DECISION_URL, () => {
      state.items = [next];
      return HttpResponse.json(signal({}, { status: "approved", decided_via: "hub" }));
    }),
  );
  renderAt(PATH);
  await press("Vào lệnh giấy", await screen.findByRole("article", SIGNAL));
  await screen.findByText("Đã duyệt qua Hub");

  const more = await screen.findByRole("button", { name: "Xem tín hiệu tiếp theo" });
  await waitFor(() => expect(drawn.at(-1)?.lines).toEqual([]));

  await userEvent.click(more);

  await waitFor(() => expect(drawn.at(-1)?.lines[0]?.price).toBe(90000));
});

it("does not say that no signal waits when it can no longer know", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  try {
    serveChart();
    renderAt(PATH);
    await screen.findByText(/Chưa có tín hiệu BTCUSDT/);
    server.use(http.get(APPROVALS_URL, () => problem("internal", 500)));

    await act(async () => {
      await vi.advanceTimersByTimeAsync(31_000);
    });

    expect(await screen.findByText(/có thể đã cũ/)).toBeInTheDocument();
    expect(screen.queryByText(/Chưa có tín hiệu/)).not.toBeInTheDocument();
  } finally {
    vi.useRealTimers();
  }
});
