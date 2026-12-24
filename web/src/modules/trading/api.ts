import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiFetch } from "../../hub/auth/api";

export type TradeStatus =
  | "rejected_by_risk"
  | "awaiting_approval"
  | "declined"
  | "cancelled_stale"
  | "placing"
  | "open"
  | "closed"
  | "failed"
  | "unknown";

export type Side = "buy" | "sell";

/** Prices, sizes and money are decimal strings, exactly as the service sends them. */
export interface Trade {
  id: string;
  symbol: string;
  side: Side;
  strategy: string;
  status: TradeStatus;
  candle_open_at: string;
  entry_price: string | null;
  stop_loss: string | null;
  take_profit: string | null;
  qty: string | null;
  leverage: number | null;
  client_order_id: string | null;
  exchange_order_id: string | null;
  approval_id: string | null;
  reject_reason: string | null;
  realized_pnl: string | null;
  fees: string | null;
  opened_at: string | null;
  closed_at: string | null;
  created_at: string;
}

export interface TradeEvent {
  at: string;
  kind: string;
  detail: Record<string, unknown>;
}

export interface TradeDetail extends Trade {
  events: TradeEvent[];
}

export interface Position {
  symbol: string;
  side: Side;
  size: string;
  entry_price: string;
  mark_price: string;
  stop_loss: string | null;
  take_profit: string | null;
  unrealized_pnl: string;
}

export interface Account {
  environment: string;
  snapshot_at: string | null;
  equity: string | null;
  available: string | null;
  positions: Position[];
  risk: {
    halted: boolean;
    halted_at: string | null;
    day: string;
    day_start_equity: string | null;
    day_loss_pct: string | null;
    trades_today: number;
    limits: Record<string, string>;
  };
}

/** Minutes, as the exchange names them. */
export const CANDLE_INTERVALS = ["1", "5", "15", "60", "240"] as const;
export type CandleInterval = (typeof CANDLE_INTERVALS)[number];

export interface Candle {
  open_at: string;
  open: string;
  high: string;
  low: string;
  close: string;
  volume: string;
}

export interface Candles {
  symbol: string;
  interval: CandleInterval;
  /** Oldest first; the last one may still be forming. */
  candles: Candle[];
}

export interface TradePage {
  items: Trade[];
  next_cursor: string | null;
}

export interface KillSwitchStarted {
  halted: boolean;
  halt_id: string;
  workflow_id: string;
}

export const POLL_MS = 30_000;
const CANDLES_POLL_MS = 5_000;
const BASE = "/api/trading/v1";
const KEY = ["trading"];

// Tab ẩn thì ngừng hỏi (`refetchIntervalInBackground: false`).
const POLLING = { refetchInterval: POLL_MS, refetchIntervalInBackground: false } as const;

async function json<T>(path: string, init: RequestInit = {}): Promise<T> {
  return (await (await apiFetch(`${BASE}${path}`, init)).json()) as T;
}

export function useTrades(filters: { status?: TradeStatus; symbol?: string } = {}) {
  return useInfiniteQuery({
    queryKey: [...KEY, "trades", filters.status ?? "all", filters.symbol ?? "all"],
    queryFn: ({ pageParam }) => {
      const params = new URLSearchParams();
      if (filters.status) params.set("status", filters.status);
      if (filters.symbol) params.set("symbol", filters.symbol);
      if (pageParam) params.set("cursor", pageParam);
      return json<TradePage>(`/trades?${params}`);
    },
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
    ...POLLING,
  });
}

export function useTrade(id: string) {
  return useQuery({
    queryKey: [...KEY, "trade", id],
    queryFn: () => json<TradeDetail>(`/trades/${id}`),
    ...POLLING,
  });
}

export function useAccount(pollMs: number = POLL_MS) {
  return useQuery({
    queryKey: [...KEY, "account"],
    queryFn: () => json<Account>("/account"),
    ...POLLING,
    refetchInterval: pollMs,
  });
}

export function useCandles(symbol: string, interval: CandleInterval) {
  return useQuery({
    queryKey: [...KEY, "candles", symbol, interval],
    queryFn: () => json<Candles>(`/candles?${new URLSearchParams({ symbol, interval })}`),
    ...POLLING,
    refetchInterval: CANDLES_POLL_MS,
  });
}

// WATCH: cả khi lỗi cũng hỏi lại: 503 nghĩa là ĐÃ halted, Hub phải hiện đúng trạng thái đó.
// WATCH: `void`, không `return`: trả promise thì mutation còn "pending" tới khi mọi query trading
// tải lại xong (kèm retry), nút kill bị khoá đúng lúc 503 bảo "bấm lại an toàn".
export function useKillSwitch() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => json<KillSwitchStarted>("/kill-switch", { method: "POST" }),
    onSettled: () => {
      void client.invalidateQueries({ queryKey: KEY });
    },
  });
}

export function useReleaseKillSwitch() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => json<{ halted: boolean }>("/kill-switch/release", { method: "POST" }),
    onSettled: () => {
      void client.invalidateQueries({ queryKey: KEY });
    },
  });
}
