import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import type {
  Kline,
  Ticker24h,
  Signal,
  Snapshot,
  BacktestTrade,
  StrategySummary,
  StrategyParams,
  LatestSignalStatus,
  MLPrediction,
  MLHealth,
  MLHistoryItem,
  MLPerformance,
} from "./types";

// In dev, Vite proxies `/api` and `/ws` to http://localhost:8000 (see vite.config.ts).
// In production, both halves usually share an origin via a reverse proxy; if not,
// set VITE_API_BASE before `vite build`.
const API_BASE =
  (import.meta as unknown as { env: Record<string, string> }).env
    ?.VITE_API_BASE ?? "";

const URL = (path: string) => `${API_BASE}${path}`;

async function getJSON<T>(path: string): Promise<T> {
  const r = await fetch(URL(path));
  if (!r.ok) {
    // Surface FastAPI's `detail` message (e.g. "ML predictor is offline …")
    // so the UI can show why a request failed, not just the status code.
    let detail = "";
    try {
      const body = await r.json();
      if (body && typeof body.detail === "string") detail = `: ${body.detail}`;
    } catch {
      /* body was not JSON */
    }
    throw new Error(`${r.status} ${r.statusText} on ${path}${detail}`);
  }
  return (await r.json()) as T;
}

function qs(extra: Record<string, string | number | undefined | null>): string {
  const sp = new URLSearchParams();
  for (const [k, v] of Object.entries(extra)) {
    if (v === undefined || v === null || v === "") continue;
    sp.set(k, String(v));
  }
  const s = sp.toString();
  return s ? `?${s}` : "";
}

function qsWithStrategy(
  base: Record<string, string | number | undefined | null>,
  p: StrategyParams,
): string {
  return qs({
    ...base,
    emaFast: p.emaFast,
    emaSlow: p.emaSlow,
    rsiPeriod: p.rsiPeriod,
    atrPeriod: p.atrPeriod,
    atrStopMult: p.atrStopMult,
    rrRatio: p.rrRatio,
    rsiLower: p.rsiLower,
    rsiUpper: p.rsiUpper,
    minConfidence: p.minConfidence,
  });
}

/* ---------- REST endpoints ---------- */

export const fetchKlines = (symbol: string, interval: string, limit = 300) =>
  getJSON<Kline[]>(`/api/market/klines${qs({ symbol, interval, limit })}`);

export const fetch24h = (symbol: string) =>
  getJSON<Ticker24h>(`/api/market/ticker${qs({ symbol })}`);

export const fetch24hMany = (symbols: string[]) =>
  getJSON<Ticker24h[]>(
    `/api/market/tickers${qs({ symbols: symbols.join(",") })}`,
  );

export const fetchDepth = (symbol: string, limit = 20) =>
  getJSON<{ bids: [string, string][]; asks: [string, string][] }>(
    `/api/market/depth${qs({ symbol, limit })}`,
  );

export interface SignalsResponse {
  signals: Signal[]; // closed candles only (no repainting)
  latest: Signal | null;
  latestStatus: LatestSignalStatus | null; // OPEN / TARGET / STOP / TIMEOUT now
  snapshot: Snapshot | null; // indicators on the current (forming) candle
  recent: Signal[]; // last 5 reversed
  lastClosedTime: number | null;
}
export const fetchSignals = (
  symbol: string,
  interval: string,
  params: StrategyParams,
  limit = 600,
) =>
  getJSON<SignalsResponse>(
    `/api/signals${qsWithStrategy({ symbol, interval, limit }, params)}`,
  );

export interface SymbolReport {
  symbol: string;
  summary: StrategySummary | null;
  tradesCount: number;
  result: {
    totalReturnPct: number;
    sharpe: number;
    maxDrawdownPct: number;
    winRate: number;
    trades: number;
    equity: { time: number; equity: number }[];
  } | null;
  error?: string;
}
export interface AnalyticsResponse {
  summary: StrategySummary;
  perSymbol: SymbolReport[];
  trades: BacktestTrade[];
  /** One equity curve for all symbols together (closed trades, exit order). */
  portfolio?: {
    equity: { time: number; equity: number }[];
    totalReturnPct: number;
    maxDrawdownPct: number;
    sharpe: number;
    closedTrades: number;
  };
}
export const fetchAnalytics = (
  symbols: string[],
  interval: string,
  params: StrategyParams,
  limit = 600,
) =>
  getJSON<AnalyticsResponse>(
    `/api/analytics${qsWithStrategy({ symbols: symbols.join(","), interval, limit }, params)}`,
  );

/** Freshness of one rate source (backend caches each one separately). */
export interface RateSourceStatus {
  available: boolean;
  updatedAt: number | null; // when the source itself last changed (unix s)
  fetchedAt: number | null; // when our backend last fetched it
  stale: boolean; // refresh failed; serving the last good rates
  error: string | null;
}
export interface ConverterRates {
  base: string;
  fiats: Record<string, number>;
  cryptos: Record<string, number>;
  updatedAt: number;
  fiat?: RateSourceStatus;
  crypto?: RateSourceStatus;
  attribution?: { text: string; url: string };
}
export const fetchConverterRates = () =>
  getJSON<ConverterRates>(`/api/converter/rates`);

export function useConverterRates(intervalMs = 60_000) {
  // Crypto prices change every second; the backend caches them 30 s and
  // currency rates 6 h, so polling every minute costs the sources nothing.
  return usePoll(() => fetchConverterRates(), [], intervalMs);
}

export interface TradesResponse {
  open: BacktestTrade[];
  closed: BacktestTrade[];
  all: BacktestTrade[];
  totalCount: number;
  openCount: number;
  closedCount: number;
}
export const fetchTrades = (symbol?: string, limit = 500) =>
  getJSON<TradesResponse>(`/api/trades${qs({ symbol, limit })}`);

export function useTrades(symbol?: string, intervalMs = 60_000, limit = 500) {
  return usePoll(
    () => fetchTrades(symbol, limit),
    [symbol ?? "all", limit],
    intervalMs,
  );
}

/* ---------- Portfolio (paper-trading bot's real results) ---------- */
export interface CompareStats {
  trades: number;
  open: number;
  closed: number;
  winRate: number | null;
  totalR: number;
}
export interface CompareBrief {
  time: number;
  closeTime?: number;
  direction: "BUY" | "SELL";
  status: string;
  rMultiple: number;
}
export interface CompareRow {
  symbol: string;
  backtest: CompareStats;
  live: CompareStats;
  matched: number;
  missed: CompareBrief[];
  extra: CompareBrief[];
  outcomeMismatches: {
    time: number;
    direction: "BUY" | "SELL";
    live: { status: string; rMultiple: number };
    backtest: { status: string; rMultiple: number };
  }[];
}
export interface PortfolioResponse {
  bot: { symbols: string[]; interval: string; firstTradeAt: number | null };
  account: {
    startEquity: number;
    riskPerTrade: number;
    balance: number;
    totalReturnPct: number;
    maxDrawdownPct: number;
    equity: { time: number; equity: number }[];
    summary: StrategySummary;
  };
  comparison: {
    windowStart: number;
    windowEnd: number | null;
    clamped: boolean;
    symbols: CompareRow[];
    total: {
      backtest: CompareStats;
      live: CompareStats;
      matched: number;
      missed: number;
      extra: number;
      outcomeMismatches: number;
    };
    errors: Record<string, string>;
  } | null;
}
export const fetchPortfolio = () => getJSON<PortfolioResponse>(`/api/portfolio`);
/** Bot account + live-vs-backtest. The comparison is cached 2 min server-side. */
export function usePortfolio(intervalMs = 120_000) {
  return usePoll(() => fetchPortfolio(), [], intervalMs);
}

/* ---------- Paper bot status (Settings page) ---------- */
export interface BotStatus {
  mode: "paper";
  running: boolean;
  symbols: string[];
  interval: string;
  pollSeconds: number;
  liveWindowCandles: number;
  maxBars: number;
  params: StrategyParams;
  startedAt: number | null;
  lastCheckAt: number | null;
  lastCheckOk: boolean | null;
  lastError: string | null;
  lastErrorAt: number | null;
  stale: boolean;
  openTrades: number;
  serverTime: number;
}
export const fetchBotStatus = () => getJSON<BotStatus>(`/api/bot/status`);
export function useBotStatus(intervalMs = 30_000) {
  return usePoll(() => fetchBotStatus(), [], intervalMs);
}

export interface OutcomesResponse {
  trades: BacktestTrade[];
  resolved: BacktestTrade[];
  open: BacktestTrade[];
}
export const fetchOutcomes = (
  symbol: string,
  interval: string,
  params: StrategyParams,
  limit = 600,
) =>
  getJSON<OutcomesResponse>(
    `/api/outcomes${qsWithStrategy({ symbol, interval, limit }, params)}`,
  );

/* ---------- ML model (LSTM, BTC/USDT 1h) ---------- */

export const fetchPrediction = () => getJSON<MLPrediction>(`/api/ml/predict`);

export const fetchMLHealth = () => getJSON<MLHealth>(`/api/ml/health`);

/**
 * Polls the ML prediction. The backend caches it per hourly candle, so a
 * 60s poll is cheap and picks up the new prediction soon after each hour.
 */
export function usePrediction(intervalMs = 60_000) {
  return usePoll(() => fetchPrediction(), [], intervalMs);
}

export const fetchMLHistory = (limit = 24) =>
  getJSON<MLHistoryItem[]>(`/api/ml/history?limit=${limit}`);

export const fetchMLPerformance = () =>
  getJSON<MLPerformance>(`/api/ml/performance`);

/** Recent predictions with their outcome (✓ / ✗ / pending). */
export function useMLHistory(limit = 24, intervalMs = 60_000) {
  return usePoll(() => fetchMLHistory(limit), [limit], intervalMs);
}

/** Live accuracy stats; they only change hourly, so poll every 5 min. */
export function useMLPerformance(intervalMs = 300_000) {
  return usePoll(() => fetchMLPerformance(), [], intervalMs);
}

/* ---------- Polling hooks ---------- */

function usePoll<T>(
  loader: () => Promise<T>,
  deps: unknown[],
  intervalMs: number,
): { data: T | null; loading: boolean; error: string | null } {
  const [data, setData] = useState<T | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const key = JSON.stringify(deps);
  useEffect(() => {
    let alive = true;
    setLoading(true);
    const load = () =>
      loader()
        .then((d) => {
          if (!alive) return;
          setData(d);
          setLoading(false);
          setError(null);
        })
        .catch((e) => {
          if (!alive) return;
          setError(String(e));
          setLoading(false);
        });
    load();
    const t = setInterval(load, intervalMs);
    return () => {
      alive = false;
      clearInterval(t);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, intervalMs]);
  return { data, loading, error };
}

export function useKlines(
  symbol: string,
  interval: string,
  intervalMs = 60_000,
  limit = 300,
) {
  return usePoll(
    () => fetchKlines(symbol, interval, limit),
    [symbol, interval, limit],
    intervalMs,
  );
}

export function useTicker(symbol: string, intervalMs = 30_000) {
  return usePoll(() => fetch24h(symbol), [symbol], intervalMs);
}

export function useDepth(symbol: string, intervalMs = 10_000, limit = 20) {
  return usePoll(() => fetchDepth(symbol, limit), [symbol, limit], intervalMs);
}

export function useMany24h(symbols: string[], intervalMs = 30_000) {
  return usePoll(() => fetch24hMany(symbols), [symbols.join(",")], intervalMs);
}

/* ---------- Strategy hooks ---------- */

export function useSignals(
  symbol: string,
  interval: string,
  params: StrategyParams,
  limit = 600,
) {
  return usePoll(
    () => fetchSignals(symbol, interval, params, limit),
    [symbol, interval, params, limit],
    60_000,
  );
}

export function useAnalytics(
  symbols: string[],
  interval: string,
  params: StrategyParams,
  limit = 600,
) {
  return usePoll(
    () => fetchAnalytics(symbols, interval, params, limit),
    [symbols.join(","), interval, params, limit],
    90_000,
  );
}

/**
 * Live outcome tracking with sonner toasts on transition OPEN -> TARGET | STOP.
 * Backend runs the backtest each poll; we keep a `Map<signalTime, prevStatus>`
 * to detect trades that were unresolved on the previous call and now resolved.
 */
export function useOutcomes(
  symbol: string,
  interval: string,
  params: StrategyParams,
  limit = 600,
) {
  const { data, loading, error } = usePoll(
    () => fetchOutcomes(symbol, interval, params, limit),
    [symbol, interval, params, limit],
    60_000,
  );
  const prevStatus = useRef<Map<number, string>>(new Map());
  const firstRun = useRef(true);

  useEffect(() => {
    if (!data) {
      prevStatus.current = new Map();
      firstRun.current = true;
      return;
    }
    const prev = prevStatus.current;
    const newlyResolved: BacktestTrade[] = [];
    for (const t of data.trades) {
      const key = t.signal.time;
      const was = prev.get(key);
      if (firstRun.current) {
        prev.set(key, t.status);
        continue;
      }
      const nowResolved = t.status === "TARGET" || t.status === "STOP";
      const wasOpen = !was || was === "OPEN" || was === "TIMEOUT";
      if (wasOpen && nowResolved) newlyResolved.push(t);
      prev.set(key, t.status);
    }
    firstRun.current = false;
    if (newlyResolved.length > 0 && !firstRun.current) {
      const pair = symbol.replace("USDT", "/USDT");
      for (const t of newlyResolved) {
        const r = t.rMultiple;
        const rStr = `${r >= 0 ? "+" : ""}${r.toFixed(2)}R`;
        if (t.status === "TARGET") {
          toast.success(`${pair} · Take Profit hit`, {
            description: `${t.signal.direction} closed at ${t.exitPrice.toFixed(2)} · ${rStr}`,
          });
        } else {
          toast.error(`${pair} · Stop Loss hit`, {
            description: `${t.signal.direction} closed at ${t.exitPrice.toFixed(2)} · ${rStr}`,
          });
        }
      }
    }
  }, [data, symbol]);

  return {
    resolved: data?.resolved ?? [],
    open: data?.open ?? [],
    trades: data?.trades ?? [],
    loading,
    error,
  };
}
