import { HttpResponse, http } from "msw";
import type { Approval } from "../../src/hub/approvals/api";
import type { Account, Candle, Position, Trade, TradeDetail } from "../../src/modules/trading/api";
import { approval } from "../approvals/support";
import { CORE, type RegistryService, serve } from "../helpers";
import { server } from "../setup";

export const TRADING: RegistryService = {
  name: "trading",
  title: "Trading",
  order: 30,
  status: "available",
  menu: [
    { label: "Biểu đồ", path: "/hub/trading/chart" },
    { label: "Nhật ký lệnh", path: "/hub/trading/journal" },
    { label: "Tài khoản", path: "/hub/trading/account" },
  ],
};

export const TRADES_URL = "*/api/trading/v1/trades";
export const CANDLES_URL = "*/api/trading/v1/candles";
export const ACCOUNT_URL = "*/api/trading/v1/account";
export const KILL_URL = "*/api/trading/v1/kill-switch";
export const RELEASE_URL = "*/api/trading/v1/kill-switch/release";

export function trade(overrides: Partial<Trade> = {}): Trade {
  return {
    id: "00000000-0000-4000-8000-000000000001",
    symbol: "BTCUSDT",
    side: "buy",
    strategy: "rsi_trend",
    status: "closed",
    candle_open_at: "2026-12-22T09:00:00Z",
    entry_price: "97450.5",
    stop_loss: "96900",
    take_profit: "98550",
    qty: "0.002",
    leverage: 2,
    client_order_id: "hub-abc",
    exchange_order_id: "ex-1",
    approval_id: null,
    reject_reason: null,
    realized_pnl: "1.2345",
    fees: "0.21",
    opened_at: "2026-12-22T09:15:00Z",
    closed_at: "2026-12-22T10:00:00Z",
    created_at: "2026-12-22T09:15:00Z",
    ...overrides,
  };
}

export function candle(overrides: Partial<Candle> = {}): Candle {
  return {
    open_at: "2026-12-22T09:00:00Z",
    open: "97450",
    high: "97500",
    low: "97400",
    close: "97460.5",
    volume: "12.3",
    ...overrides,
  };
}

export function detail(overrides: Partial<TradeDetail> = {}): TradeDetail {
  return { ...trade(), events: [], ...overrides };
}

export function position(overrides: Partial<Position> = {}): Position {
  return {
    symbol: "BTCUSDT",
    side: "buy",
    size: "0.002",
    entry_price: "97450.5",
    mark_price: "97500",
    stop_loss: "96900",
    take_profit: "98550",
    unrealized_pnl: "0.099",
    ...overrides,
  };
}

export function account(
  overrides: Partial<Account> = {},
  risk: Partial<Account["risk"]> = {},
): Account {
  return {
    environment: "paper",
    snapshot_at: "2026-12-22T10:00:00Z",
    equity: "10000.50000000",
    available: "9900",
    positions: [],
    risk: {
      halted: false,
      halted_at: null,
      day: "2026-12-22",
      day_start_equity: "10100",
      day_loss_pct: "0.009851485148",
      trades_today: 2,
      limits: { max_daily_loss: "0.03", max_trades_per_day: "5" },
      ...risk,
    },
    ...overrides,
  };
}

/** The request a trade waits on, with the fields `trading` puts in it (`_approval_spec`). */
export function signal(
  details: Record<string, unknown> = {},
  overrides: Partial<Approval> = {},
): Approval {
  return approval({
    kind: "trading.entry",
    title: "Long BTCUSDT 0.002 @ 96400.5 · SL 95600 · TP 97600 · rsi_trend · rủi ro 1.61 USDT",
    details: {
      trade_id: "00000000-0000-4000-8000-000000000001",
      symbol: "BTCUSDT",
      side: "buy",
      strategy: "rsi_trend",
      entry: "96400.50",
      stop_loss: "95600.00",
      take_profit: "97600.00",
      qty: "0.002",
      risk: "1.601",
      ...details,
    },
    ...overrides,
  });
}

/** A logged-in Hub with `trading`; the account answers with whatever `state.account` holds. */
export function serveAccount(initial: Account = account()) {
  serve([CORE, TRADING]);
  const state = { account: initial };
  server.use(http.get(ACCOUNT_URL, () => HttpResponse.json(state.account)));
  return state;
}

export function problem(slug: string, status: number) {
  return HttpResponse.json(
    { type: `urn:hub:problem:${slug}`, title: slug, status, detail: slug },
    { status, headers: { "Content-Type": "application/problem+json" } },
  );
}
