import { useEffect, useRef, useState } from "react";
import type { Kline, Ticker24h } from "./types";

/**
 * WebSocket client — connects to the backend `/ws` relay, which maintains
 * an upstream Binance combined stream and relays events to all connected
 * frontend clients. Single source of truth for real-time market data.
 *
 * The backend passes through Binance payloads unchanged; this module
 * normalizes them into the same `Kline` / `Ticker24h` / depth shapes the
 * REST hooks already produce, so components can swap polling → WS without
 * changing their rendering logic.
 */

const BACKOFF = [1000, 2000, 5000, 15000];

/**
 * Binance kline message (the `data` field of the upstream payload).
 * Binance docs: https://developers.binance.com/docs/binance-spot-api-docs/web-socket-streams
 */
interface BinanceKline {
  e: "kline";
  E: number; // event time (ms)
  s: string; // symbol
  k: {
    t: number; // kline start time (ms)
    T: number; // kline close time (ms)
    s: string;
    i: string; // interval
    o: string; // open
    h: string; // high
    l: string; // low
    c: string; // close
    v: string; // base volume
    x: boolean; // is this kline closed?
    q: string; // quote volume
    n: number; // number of trades
  };
}

interface BinanceTicker {
  e: "24hrTicker";
  E: number;
  s: string;
  p: string; // price change
  P: string; // price change percent
  h: string; // high
  l: string; // low
  v: string; // volume
  q: string; // quote volume
  c: string; // last price
}

interface BinanceDepth {
  lastUpdateId: number;
  bids: [string, string][];
  asks: [string, string][];
}

interface RelayMessage {
  stream: "kline" | "ticker" | "depth";
  symbol: string;
  data: BinanceKline | BinanceTicker | BinanceDepth;
}

function klineFromBinance(d: BinanceKline): Kline {
  const k = d.k;
  return {
    time: k.t / 1000,
    open: parseFloat(k.o),
    high: parseFloat(k.h),
    low: parseFloat(k.l),
    close: parseFloat(k.c),
    volume: parseFloat(k.v),
  };
}

function tickerFromBinance(d: BinanceTicker): Ticker24h {
  return {
    symbol: d.s,
    lastPrice: d.c,
    priceChangePercent: d.P,
    highPrice: d.h,
    lowPrice: d.l,
    volume: d.v,
    quoteVolume: d.q,
  };
}

/**
 * Manages a single WebSocket connection to the backend relay for a set of
 * streams. Reconnects with exponential backoff. Holds the latest snapshot
 * per stream type and exposes it via callbacks.
 *
 * Each component-level hook below calls this low-level manager.
 */
function useRelay(
  streamsParam: string,
  handlers: {
    onKline?: (k: Kline, isFinal: boolean) => void;
    onTicker?: (t: Ticker24h) => void;
    onDepth?: (d: { bids: [string, string][]; asks: [string, string][] }) => void;
  },
) {
  const handlersRef = useRef(handlers);
  handlersRef.current = handlers;

  useEffect(() => {
    if (!streamsParam) return;
    let alive = true;
    let ws: WebSocket | null = null;
    let backoffIdx = 0;
    let reconnectTimer: ReturnType<typeof setTimeout> | null = null;

    const connect = () => {
      const url = `${location.origin.replace(/^http/, "ws")}/ws?streams=${streamsParam}`;
      // In dev, Vite proxies /ws to the backend (see vite.config.ts).
      // In prod, same origin should serve the backend; if not, adjust VITE_WS_BASE.
      const wsBase = (import.meta as unknown as { env: Record<string, string> }).env?.VITE_WS_BASE;
      const finalUrl = wsBase ? `${wsBase}/ws?streams=${streamsParam}` : url;
      ws = new WebSocket(finalUrl);

      ws.onopen = () => {
        backoffIdx = 0;
      };

      ws.onmessage = (ev) => {
        if (!alive) return;
        try {
          const msg: RelayMessage = JSON.parse(ev.data);
          switch (msg.stream) {
            case "kline":
              handlersRef.current.onKline?.(klineFromBinance(msg.data as BinanceKline), (msg.data as BinanceKline).k.x);
              break;
            case "ticker":
              handlersRef.current.onTicker?.(tickerFromBinance(msg.data as BinanceTicker));
              break;
            case "depth":
              handlersRef.current.onDepth?.(msg.data as BinanceDepth);
              break;
          }
        } catch {
          /* ignore malformed messages */
        }
      };

      ws.onclose = () => {
        if (!alive) return;
        const delay = BACKOFF[Math.min(backoffIdx, BACKOFF.length - 1)];
        backoffIdx++;
        reconnectTimer = setTimeout(connect, delay);
      };

      ws.onerror = () => {
        ws?.close();
      };
    };

    connect();

    return () => {
      alive = false;
      if (reconnectTimer) clearTimeout(reconnectTimer);
      ws?.close();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [streamsParam]);
}

/* ---------- Component hooks ---------- */

/**
 * Real-time kline stream. Seeds from REST on mount (so the chart paints
 * immediately with 600 historical candles), then updates the forming
 * candle on every kline message and appends a new candle when the
 * current one closes (isFinal=true).
 *
 * Returns `klines` (always the full array), plus the last update info.
 */
export function useKlineStream(symbol: string, interval: string, limit = 600) {
  const [klines, setKlines] = useState<Kline[]>([]);
  const [loading, setLoading] = useState(true);
  const streamsParam = `kline:${symbol.toLowerCase()}:${interval}`;

  // Seed from REST on mount / when symbol+interval changes.
  useEffect(() => {
    let alive = true;
    setLoading(true);
    (async () => {
      try {
        const r = await fetch(`/api/market/klines?symbol=${symbol}&interval=${interval}&limit=${limit}`);
        if (!alive) return;
        // On an error (e.g. Binance unreachable) the body is {detail: "..."},
        // not candles: keep the chart empty instead of crashing the page.
        const data: unknown = r.ok ? await r.json() : null;
        setKlines(Array.isArray(data) ? (data as Kline[]) : []);
        setLoading(false);
      } catch {
        if (alive) setLoading(false);
      }
    })();
    return () => {
      alive = false;
    };
  }, [symbol, interval, limit]);

  // Update forming candle live via WS.
  useRelay(streamsParam, {
    onKline: (k, isFinal) => {
      setKlines((prev) => {
        if (prev.length === 0) return [k];
        const last = prev[prev.length - 1];
        if (k.time === last.time) {
          // replace forming candle
          const next = prev.slice(0, -1);
          next.push(k);
          return next;
        } else if (k.time > last.time) {
          // new candle — append (cap the array at `limit` to avoid unbounded growth)
          const next = isFinal ? [...prev, k] : [...prev, k];
          if (next.length > limit) next.shift();
          return next;
        }
        return prev; // out-of-order or stale; ignore
      });
    },
  });

  return { klines, loading };
}

/**
 * Real-time 24h ticker stream. Seeds from REST on mount, then updates
 * ~1/sec from the WS stream. Returns the latest `Ticker24h`.
 */
export function useTickerStream(symbol: string) {
  const [ticker, setTicker] = useState<Ticker24h | null>(null);
  const streamsParam = `ticker:${symbol.toLowerCase()}`;

  useEffect(() => {
    let alive = true;
    (async () => {
      try {
        const r = await fetch(`/api/market/ticker?symbol=${symbol}`);
        if (!alive || !r.ok) return; // error body is not a ticker; wait for the WS
        setTicker((await r.json()) as Ticker24h);
      } catch {
        /* handled by WS */
      }
    })();
    return () => {
      alive = false;
    };
  }, [symbol]);

  useRelay(streamsParam, {
    onTicker: (t) => setTicker(t),
  });

  return ticker;
}

/** Order book snapshot plus the time (ms) it arrived in the browser. */
export interface DepthSnapshot {
  bids: [string, string][];
  asks: [string, string][];
  receivedAt: number;
}

/**
 * Real-time depth (order book) stream. Seeds from REST on mount, then
 * receives a full top-N snapshot every 100ms from the backend relay.
 * This is the simplest correct pattern — Binance's `@depth20@100ms`
 * stream sends ready-to-render partial book snapshots (no diffing
 * required).
 *
 * Each snapshot carries `receivedAt` so the UI can tell when the feed has
 * stopped (frozen numbers would otherwise look live). Switching symbol
 * clears the old book so another coin's prices are never shown.
 */
export function useDepthStream(symbol: string, levels = 20) {
  const [depth, setDepth] = useState<DepthSnapshot | null>(null);
  const streamsParam = `depth:${symbol.toLowerCase()}:${levels}`;

  useEffect(() => {
    let alive = true;
    setDepth(null);
    (async () => {
      try {
        const r = await fetch(`/api/market/depth?symbol=${symbol}&limit=${levels}`);
        if (!alive || !r.ok) return; // e.g. Binance error: keep waiting for the WS
        const d = (await r.json()) as { bids: [string, string][]; asks: [string, string][] };
        if (alive) setDepth({ bids: d.bids, asks: d.asks, receivedAt: Date.now() });
      } catch {
        /* handled by WS */
      }
    })();
    return () => {
      alive = false;
    };
  }, [symbol, levels]);

  useRelay(streamsParam, {
    onDepth: (d) => setDepth({ bids: d.bids, asks: d.asks, receivedAt: Date.now() }),
  });

  return depth;
}

/**
 * Real-time ticker stream for multiple symbols. Seeds from REST, then
 * updates each ticker individually as WS events arrive.
 *
 * Returns an array of `Ticker24h` matching the order of `symbols`.
 */
export function useManyTickerStream(symbols: string[]) {
  const [tickers, setTickers] = useState<Record<string, Ticker24h>>({});
  const streamsParam = symbols.map((s) => `ticker:${s.toLowerCase()}`).join(",");

  // Seed from REST on mount.
  useEffect(() => {
    let alive = true;
    (async () => {
      try {
        const r = await fetch(`/api/market/tickers?symbols=${symbols.join(",")}`);
        if (!alive || !r.ok) return; // error body is not a list; wait for the WS
        const data: unknown = await r.json();
        if (!Array.isArray(data)) return;
        const map: Record<string, Ticker24h> = {};
        for (const t of data as Ticker24h[]) map[t.symbol] = t;
        setTickers(map);
      } catch {
        /* handled by WS */
      }
    })();
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [symbols.join(",")]);

  useRelay(streamsParam, {
    onTicker: (t) => {
      setTickers((prev) => ({ ...prev, [t.symbol]: t }));
    },
  });

  return symbols.map((s) => tickers[s] ?? ({ symbol: s, lastPrice: "0", priceChangePercent: "0", highPrice: "0", lowPrice: "0", volume: "0", quoteVolume: "0" } as Ticker24h));
}
