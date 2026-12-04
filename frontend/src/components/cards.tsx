import {
  ArrowUpRight,
  Activity,
  Zap,
  TrendingUp,
  Target,
  Repeat,
  Sparkles,
  CheckCircle2,
  XCircle,
  Clock,
} from "lucide-react";
import { Link } from "@tanstack/react-router";
import type { BacktestTrade, LatestSignalStatus, Signal } from "@/lib/types";
import { toast } from "sonner";

import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { useSignals, useAnalytics, useTrades, fetchKlines } from "@/lib/api";
import { useTickerStream, useDepthStream, useManyTickerStream } from "@/lib/ws";
import { fmtUsd, fmtNum } from "@/lib/utils";
import type { Ticker24h } from "@/lib/types";
import { useStrategyParams } from "@/lib/params-store";
import { getPrefs } from "@/lib/prefs";
import { useEffect, useMemo, useRef, useState } from "react";

/* ---------- 1. Hero ---------- */
export function WelcomeCard({ symbol }: { symbol: string }) {
  const pair = symbol.replace("USDT", "/USDT");
  return (
    <section className="card-surface card-in relative overflow-hidden">
      <div className="pointer-events-none absolute inset-0">
        <div className="absolute -right-24 -top-24 h-64 w-64 rounded-full bg-gold/10 blur-3xl" />
        <div className="absolute -left-16 bottom-0 h-48 w-48 rounded-full bg-profit/5 blur-3xl" />
        <div
          className="absolute inset-0 opacity-[0.04]"
          style={{
            backgroundImage:
              "linear-gradient(rgba(255,255,255,0.6) 1px,transparent 1px),linear-gradient(90deg,rgba(255,255,255,0.6) 1px,transparent 1px)",
            backgroundSize: "28px 28px",
            maskImage:
              "radial-gradient(ellipse at left, black, transparent 70%)",
            WebkitMaskImage:
              "radial-gradient(ellipse at left, black, transparent 70%)",
          }}
        />
      </div>

      <div className="relative flex flex-col gap-6 lg:flex-row lg:items-center lg:justify-between">
        <div className="flex flex-col gap-4">
          <div className="flex items-center gap-2">
            <span className="h-2 w-2 rounded-full bg-profit pulse-dot" />
            <span className="text-[11px] font-semibold uppercase tracking-widest text-profit">
              Engine Live
            </span>
          </div>

          <div>
            <h1 className="font-display text-4xl font-bold leading-tight tracking-tight">
              SS <span className="text-gold-light">Neural</span>
              <span className="ml-3 align-middle text-sm font-medium text-muted-foreground">
                AI Trading Dashboard
              </span>
            </h1>
            <p className="mt-2 max-w-xl text-sm text-muted-foreground">
              Low-risk EMA/RSI/MACD engine generating entry, take-profit and
              stop-loss for{" "}
              <span className="font-mono-data text-gold-light">{pair}</span> —
              backtested with a fixed 2:1 reward-to-risk on real Binance data,
              served by the Python backend.
            </p>
          </div>

          <nav className="flex items-center gap-2">
            <Link
              to="/signals"
              className="group inline-flex items-center gap-1.5 rounded-lg bg-gold px-4 py-2 text-xs font-semibold text-primary-foreground transition hover:bg-gold-light whitespace-nowrap"
            >
              <Sparkles className="h-3.5 w-3.5" /> Live Signals
              <ArrowUpRight className="h-3.5 w-3.5 transition-transform group-hover:translate-x-0.5" />
            </Link>
            <Link
              to="/analytics"
              className="inline-flex items-center gap-1.5 rounded-lg border border-white/10 bg-white/[0.02] px-4 py-2 text-xs font-semibold text-white transition hover:border-gold/30 hover:bg-white/[0.05] whitespace-nowrap"
            >
              <TrendingUp className="h-3.5 w-3.5 text-gold" /> Analytics
            </Link>
            <Link
              to="/converter"
              className="inline-flex items-center gap-1.5 rounded-lg border border-white/10 bg-white/[0.02] px-4 py-2 text-xs font-semibold text-white transition hover:border-gold/30 hover:bg-white/[0.05] whitespace-nowrap"
            >
              Converter
            </Link>
            <Link
              to="/portfolio"
              className="inline-flex items-center gap-1.5 rounded-lg border border-white/10 bg-white/[0.02] px-4 py-2 text-xs font-semibold text-white transition hover:border-gold/30 hover:bg-white/[0.05] whitespace-nowrap"
            >
              Portfolio
            </Link>
            <Link
              to="/settings"
              className="inline-flex items-center gap-1.5 rounded-lg px-3 py-2 text-xs font-medium text-muted-foreground transition hover:text-gold whitespace-nowrap"
            >
              Tune strategy
            </Link>
          </nav>
        </div>

        <div className="grid w-full grid-cols-3 gap-2.5 lg:w-auto lg:grid-cols-1 lg:gap-1.5 lg:pl-6 lg:border-l lg:border-white/5">
          <HeroStat label="Strategy" value="EMA·RSI·MACD" />
          <HeroStat label="Risk" value="2:1 R:R" />
          <HeroStat label="Backend" value="FastAPI" />
        </div>
      </div>
    </section>
  );
}

function HeroStat({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-xl border border-white/5 bg-background/40 px-3 py-2.5 lg:min-w-[160px]">
      <div className="text-[10px] uppercase tracking-wider text-muted-foreground">
        {label}
      </div>
      <div className="mt-0.5 font-mono-data text-xs font-semibold text-gold-light">
        {value}
      </div>
    </div>
  );
}

/* ---------- 2. Price Card ---------- */
export function PriceCard({ symbol }: { symbol: string }) {
  const data = useTickerStream(symbol);
  const price = data ? parseFloat(data.lastPrice) : null;
  const change = data ? parseFloat(data.priceChangePercent) : null;
  const positive = (change ?? 0) >= 0;
  const spark = usePseudoSpark(price ?? 0);
  return (
    <div className="card-surface card-hover card-in flex flex-col justify-between gap-3">
      <div className="flex items-center justify-between">
        <span className="text-xs font-medium text-muted-foreground">
          {symbol.replace("USDT", "/USDT")}
        </span>
        <span
          className={`text-xs font-semibold ${positive ? "text-profit" : "text-loss"}`}
        >
          {change === null
            ? "—"
            : `${positive ? "+" : ""}${change.toFixed(2)}%`}
        </span>
      </div>
      <div className="font-display text-3xl font-bold tracking-tight">
        {price === null ? "—" : fmtUsd(price, price > 100 ? 2 : 4)}
      </div>
      <div className="h-10">
        <ResponsiveContainer>
          <AreaChart data={spark}>
            <defs>
              <linearGradient id="sp" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="#C9A96E" stopOpacity={0.6} />
                <stop offset="100%" stopColor="#C9A96E" stopOpacity={0} />
              </linearGradient>
            </defs>
            <Area
              type="monotone"
              dataKey="v"
              stroke="#C9A96E"
              strokeWidth={1.5}
              fill="url(#sp)"
            />
          </AreaChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}

function usePseudoSpark(seed: number) {
  return Array.from({ length: 24 }, (_, i) => {
    const jitter =
      Math.sin(i * 1.3 + seed * 0.0001) * 0.4 + Math.cos(i * 0.6) * 0.3;
    return { v: 100 + jitter * 10 + i * 0.4 };
  });
}

/* ---------- 5. Signal Feed (backend /api/signals) ---------- */
/* Signal Engine helpers ------------------------------------------------- */

const HOUR_S = 3600;

/** When the trade was entered: the signal candle's close (falls back to
 *  open time + 1h for older backend responses). */
function entryTimeOf(s: Signal): number {
  return s.closeTime ?? s.time + HOUR_S;
}

function fmtAge(fromSec: number, nowMs: number): string {
  const mins = Math.max(0, Math.floor((nowMs / 1000 - fromSec) / 60));
  if (mins < 60) return `${mins}m ago`;
  const h = Math.floor(mins / 60);
  if (h < 48) return `${h}h ${mins % 60}m ago`;
  return `${Math.floor(h / 24)}d ${h % 24}h ago`;
}

function fmtDateTime(sec: number): string {
  return new Date(sec * 1000).toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
}

const STATUS_META: Record<
  LatestSignalStatus["status"],
  { label: string; cls: string; done: boolean }
> = {
  OPEN: { label: "Active", cls: "bg-gold/15 text-gold", done: false },
  TARGET: {
    label: "Hit take profit",
    cls: "bg-profit/15 text-profit",
    done: true,
  },
  STOP: { label: "Hit stop loss", cls: "bg-loss/15 text-loss", done: true },
  TIMEOUT: {
    label: "Expired",
    cls: "bg-white/10 text-muted-foreground",
    done: true,
  },
};

/** Short result for a Recent-signals row: outcome + R gained/lost. */
function recentResult(s: Signal): { text: string; cls: string; title: string } {
  const st = s.status;
  if (!st) return { text: "—", cls: "text-muted-foreground", title: "" };
  const price = st.status === "OPEN" ? st.lastPrice : st.exitPrice;
  const r = price == null ? null : rNow(s, price);
  const rTxt = r == null ? "" : ` ${r >= 0 ? "+" : ""}${r.toFixed(2)}R`;
  switch (st.status) {
    case "TARGET":
      return {
        text: `TP${rTxt}`,
        cls: "bg-profit/15 text-profit",
        title: "Hit take profit",
      };
    case "STOP":
      return {
        text: `SL${rTxt}`,
        cls: "bg-loss/15 text-loss",
        title: "Hit stop loss",
      };
    case "TIMEOUT":
      return {
        text: `Expired${rTxt}`,
        cls: "bg-white/10 text-muted-foreground",
        title: `No TP/SL within ${st.maxBars} candles; closed at market`,
      };
    default:
      return {
        text: `Open${rTxt}`,
        cls: "bg-gold/15 text-gold",
        title: `Still running · ${st.barsElapsed}/${st.maxBars} candles`,
      };
  }
}

/** Profit/loss so far in R (multiples of the risked amount). */
function rNow(s: Signal, price: number): number {
  const risk = Math.abs(s.entry - s.stop) || 1;
  return (s.direction === "BUY" ? price - s.entry : s.entry - price) / risk;
}

export function SignalCard({ symbol }: { symbol: string }) {
  const params = useStrategyParams();
  const { data, loading } = useSignals(symbol, "1h", params, 600);
  const latest = data?.latest ?? null;
  const status = data?.latestStatus ?? null;
  const meta = status ? STATUS_META[status.status] : null;
  const nowMs = Date.now();
  const snap = data?.snapshot ?? null;
  const recent = data?.recent ?? [];
  const rrRatio = params.rrRatio;

  const pair = symbol.replace("USDT", "/USDT");
  const dir = latest?.direction ?? "FLAT";
  const dirClass =
    dir === "BUY"
      ? "text-profit"
      : dir === "SELL"
        ? "text-loss"
        : "text-muted-foreground";
  const dirLabel = dir === "FLAT" ? "NO TRADE" : dir;
  const priceDigits = (latest?.entry ?? snap?.price ?? 0) > 100 ? 2 : 4;

  return (
    <div className="card-surface card-in flex h-full flex-col gap-4">
      <div className="flex items-center justify-between">
        <h3 className="text-sm font-semibold">Signal Engine</h3>
        <span className="flex items-center gap-1.5 text-[10px] uppercase tracking-wider text-muted-foreground">
          <Activity className="h-3.5 w-3.5 text-gold" />
          EMA·RSI·MACD
        </span>
      </div>
      <div className="rounded-2xl border bg-background/50 p-4">
        {loading && !latest ? (
          <div className="py-8 text-center text-xs text-muted-foreground">
            Analyzing {pair}…
          </div>
        ) : (
          <>
            <div className="flex items-baseline justify-between">
              <span className={`font-display text-3xl font-bold ${dirClass}`}>
                {dirLabel}
              </span>
              <span className="text-xs text-muted-foreground">{pair} · 1h</span>
            </div>
            {latest ? (
              <>
                <div className="mt-2 flex flex-wrap items-center gap-2 text-[11px]">
                  {meta && (
                    <span
                      className={`rounded-md px-2 py-0.5 font-semibold ${meta.cls}`}
                    >
                      {meta.label}
                    </span>
                  )}
                  <span className="text-muted-foreground">
                    Latest signal · entered {fmtAge(entryTimeOf(latest), nowMs)}
                  </span>
                </div>
                {status && meta && !meta.done && status.lastPrice != null && (
                  <div className="mt-1 text-[11px] text-muted-foreground">
                    Now {fmtUsd(status.lastPrice, priceDigits)} ·{" "}
                    <span
                      className={
                        rNow(latest, status.lastPrice) >= 0
                          ? "text-profit"
                          : "text-loss"
                      }
                    >
                      {rNow(latest, status.lastPrice) >= 0 ? "+" : ""}
                      {rNow(latest, status.lastPrice).toFixed(2)}R
                    </span>{" "}
                    · {status.barsElapsed}/{status.maxBars} candles before
                    expiry
                  </div>
                )}
                {status && meta?.done && (
                  <div className="mt-1 text-[11px] text-muted-foreground">
                    {status.status === "TIMEOUT"
                      ? `Closed after ${status.maxBars} candles without hitting TP or SL`
                      : `Closed at ${fmtUsd(status.exitPrice ?? 0, priceDigits)}`}
                    {status.exitTime != null &&
                      ` · ${fmtDateTime(status.exitTime)}`}{" "}
                    — waiting for a new signal.
                  </div>
                )}
                <div className="mt-3 flex items-center gap-2">
                  <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-white/5">
                    <div
                      className="h-full rounded-full bg-gradient-to-r from-gold to-gold-light"
                      style={{ width: `${latest.confidence}%` }}
                    />
                  </div>
                  <span className="text-xs font-mono-data text-gold">
                    {latest.confidence}%
                  </span>
                </div>
                <div className="mt-3 grid grid-cols-3 gap-2 text-[11px]">
                  <Metric
                    label="Entry"
                    value={fmtUsd(latest.entry, priceDigits)}
                  />
                  <Metric
                    label="Take Profit"
                    value={fmtUsd(latest.target, priceDigits)}
                    tone="profit"
                  />
                  <Metric
                    label="Stop Loss"
                    value={fmtUsd(latest.stop, priceDigits)}
                    tone="loss"
                  />
                </div>
                <div className="mt-3 grid grid-cols-2 gap-2 text-[11px]">
                  <Metric
                    label="Risk (ATR)"
                    value={fmtUsd(latest.atr, priceDigits)}
                  />
                  <Metric label="R:R" value={`${rrRatio}:1`} tone="profit" />
                </div>
                <div className="mt-3 flex flex-col gap-1 rounded-lg bg-white/[0.03] px-3 py-2">
                  <div className="flex items-center justify-between text-[10px] uppercase tracking-wider text-muted-foreground">
                    <span title="Signals use closed candles only">
                      Entered at candle close
                    </span>
                  </div>
                  <div className="font-mono-data text-xs font-semibold text-white">
                    {new Date(entryTimeOf(latest) * 1000).toLocaleString(
                      undefined,
                      {
                        year: "numeric",
                        month: "short",
                        day: "numeric",
                        hour: "2-digit",
                        minute: "2-digit",
                        hour12: false,
                      },
                    )}
                  </div>
                </div>
              </>
            ) : (
              <div className="mt-3 flex flex-col gap-2 text-xs text-muted-foreground">
                <p>
                  No signal on closed candles in the last ~25 days — waiting for
                  a confirmed setup.
                </p>
                {snap && (
                  <div className="mt-1 grid grid-cols-3 gap-2 text-[11px]">
                    <Metric label="Trend" value={snap.trend} />
                    <Metric
                      label="RSI"
                      value={Number.isNaN(snap.rsi) ? "—" : snap.rsi.toFixed(1)}
                    />
                    <Metric
                      label="Price"
                      value={fmtUsd(snap.price, priceDigits)}
                    />
                  </div>
                )}
              </div>
            )}
            {snap && (
              <div className="mt-3 flex flex-wrap gap-2 text-[10px] text-muted-foreground font-mono-data">
                <span className="text-gold">Now:</span>
                <span>
                  RSI: {Number.isNaN(snap.rsi) ? "—" : snap.rsi.toFixed(1)}
                </span>
                <span>
                  · MACD:{" "}
                  {Number.isNaN(snap.macdHist) ? "—" : snap.macdHist.toFixed(2)}
                </span>
                <span>
                  · EMA{params.emaFast}{" "}
                  {Number.isNaN(snap.emaFast) ? "—" : snap.emaFast.toFixed(2)}
                </span>
                <span>
                  · EMA{params.emaSlow}{" "}
                  {Number.isNaN(snap.emaSlow) ? "—" : snap.emaSlow.toFixed(2)}
                </span>
              </div>
            )}
          </>
        )}
      </div>
      <div className="flex flex-col gap-1">
        <div className="mb-1 flex items-center justify-between text-[10px] uppercase tracking-wider text-muted-foreground">
          <span>Recent signals</span>
          <span>{recent.length}</span>
        </div>
        {recent.length === 0 && (
          <div className="px-2 py-1.5 text-xs text-muted-foreground">
            No recent signals.
          </div>
        )}
        {recent.length > 0 && (
          <div className="grid grid-cols-[auto_auto_auto_1fr] gap-x-3 px-2 text-[9px] uppercase tracking-wider text-muted-foreground">
            <span>Entered</span>
            <span>Side</span>
            <span className="text-right">Conf.</span>
            <span className="text-right">Result</span>
          </div>
        )}
        {recent.map((s, i) => {
          const res = recentResult(s);
          return (
            <div
              key={i}
              className="grid grid-cols-[auto_auto_auto_1fr] items-center gap-x-3 rounded-lg px-2 py-1.5 text-xs hover:bg-white/5"
            >
              <span className="whitespace-nowrap font-mono-data text-[11px] text-muted-foreground">
                {fmtDateTime(entryTimeOf(s))}
              </span>
              <span
                className={s.direction === "BUY" ? "text-profit" : "text-loss"}
              >
                {s.direction}
              </span>
              <span className="text-right font-mono-data text-gold">
                {s.confidence}%
              </span>
              <span
                className={`justify-self-end whitespace-nowrap rounded-md px-1.5 py-0.5 font-mono-data text-[11px] font-semibold ${res.cls}`}
                title={res.title}
              >
                {res.text}
              </span>
            </div>
          );
        })}
      </div>
    </div>
  );
}

function Metric({
  label,
  value,
  tone,
}: {
  label: string;
  value: string;
  tone?: "profit" | "loss";
}) {
  return (
    <div className="rounded-lg bg-white/[0.03] p-2">
      <div className="text-[9px] uppercase tracking-wide text-muted-foreground">
        {label}
      </div>
      <div
        className={`font-mono-data text-xs font-semibold ${tone === "profit" ? "text-profit" : tone === "loss" ? "text-loss" : ""}`}
      >
        {value}
      </div>
    </div>
  );
}

/* ---------- 6. Metric Cards ---------- */
export function MetricCard({
  label,
  value,
  tone,
}: {
  label: string;
  value: string;
  tone?: "profit" | "loss" | "gold";
}) {
  const cls =
    tone === "profit"
      ? "text-profit"
      : tone === "loss"
        ? "text-loss"
        : tone === "gold"
          ? "text-gold"
          : "";
  return (
    <div className="card-surface card-hover card-in flex flex-col justify-between gap-2">
      <div className="text-[11px] uppercase tracking-widest text-muted-foreground">
        {label}
      </div>
      <div className={`font-display text-2xl font-bold ${cls}`}>{value}</div>
    </div>
  );
}

/* ---------- 8. Equity Curve (real backend data) ---------- */
export function EquityCurveCard({
  equity,
  totalReturnPct,
  subtitle,
  title = "Strategy Equity Curve",
  emptyText = "Running backtest…",
}: {
  equity?: { time: number; equity: number }[];
  totalReturnPct?: number;
  /** Optional one-line explanation under the title. */
  subtitle?: string;
  title?: string;
  /** Shown when there is nothing to plot yet. */
  emptyText?: string;
}) {
  const rows = useMemo(
    () =>
      (equity ?? []).map((e) => ({
        label: new Date(e.time * 1000).toLocaleDateString(undefined, {
          month: "short",
          day: "numeric",
        }),
        v: Math.round(e.equity),
      })),
    [equity],
  );
  const ret = totalReturnPct ?? 0;
  const retTone = ret >= 0 ? "text-profit" : "text-loss";
  return (
    <div className="card-surface card-in flex flex-col gap-3">
      <div className="flex items-center justify-between gap-3">
        <div>
          <h3 className="text-sm font-semibold">{title}</h3>
          {subtitle && (
            <p className="mt-0.5 text-[11px] text-muted-foreground">{subtitle}</p>
          )}
        </div>
        <span className={`shrink-0 text-xs font-mono-data ${retTone}`}>
          {ret >= 0 ? "+" : ""}
          {ret.toFixed(1)}%
        </span>
      </div>
      <div className="h-56">
        {rows.length === 0 ? (
          <div className="grid h-full place-items-center text-xs text-muted-foreground">
            {emptyText}
          </div>
        ) : (
          <ResponsiveContainer>
            <AreaChart
              data={rows}
              margin={{ top: 10, right: 10, left: 0, bottom: 0 }}
            >
              <defs>
                <linearGradient id="eq" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor="#C9A96E" stopOpacity={0.5} />
                  <stop offset="100%" stopColor="#C9A96E" stopOpacity={0} />
                </linearGradient>
              </defs>
              <XAxis
                dataKey="label"
                tick={{ fill: "#8892A4", fontSize: 10 }}
                axisLine={false}
                tickLine={false}
                minTickGap={24}
              />
              <YAxis
                tick={{ fill: "#8892A4", fontSize: 10 }}
                axisLine={false}
                tickLine={false}
                width={50}
                tickFormatter={(v) => `$${(v / 1000).toFixed(1)}k`}
              />
              <Tooltip
                contentStyle={{
                  background: "#111827",
                  border: "1px solid rgba(255,255,255,0.06)",
                  borderRadius: 12,
                  fontSize: 12,
                }}
                labelStyle={{ color: "#8892A4" }}
                formatter={(v) => [`$${Number(v).toLocaleString()}`, "Equity"]}
              />
              <Area
                type="monotone"
                dataKey="v"
                stroke="#E8C99A"
                strokeWidth={2}
                fill="url(#eq)"
              />
            </AreaChart>
          </ResponsiveContainer>
        )}
      </div>
    </div>
  );
}

/* ---------- 8d. Performance summary (4 metrics in ONE card) ---------- */
export function PerformanceSummaryCard({
  symbol,
  className = "",
}: {
  symbol: string;
  className?: string;
}) {
  const params = useStrategyParams();
  const { data, loading } = useAnalytics([symbol], "1h", params, 600);
  const report = data?.perSymbol?.find((r) => r.symbol === symbol) ?? null;
  const r = report?.result;
  const pair = symbol.replace("USDT", "");

  const items = useMemo(() => {
    if (!r) return null;
    return [
      {
        label: `Return (${pair})`,
        value: `${r.totalReturnPct >= 0 ? "+" : ""}${r.totalReturnPct.toFixed(1)}%`,
        tone: r.totalReturnPct >= 0 ? ("profit" as const) : ("loss" as const),
        sub: "Cumulative",
      },
      {
        label: "Sharpe (est.)",
        value: r.sharpe.toFixed(2),
        tone: undefined as "profit" | "loss" | "gold" | undefined,
        sub: "Per-trade R",
      },
      {
        label: "Max Drawdown",
        value: `${r.maxDrawdownPct.toFixed(1)}%`,
        tone: "loss" as const,
        sub: "Peak-to-trough",
      },
      {
        label: "Win Rate",
        value: `${r.winRate.toFixed(1)}%`,
        tone: "gold" as const,
        sub: "Decided trades",
      },
    ];
  }, [r, pair]);

  return (
    <section
      className={`card-surface card-in flex flex-col gap-4 ${className}`}
    >
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          <TrendingUp className="h-4 w-4 text-gold" />
          <h3 className="text-sm font-semibold">Performance Summary</h3>
        </div>
        <span className="text-[10px] uppercase tracking-wider text-muted-foreground">
          {pair}/USDT · 1h · live
        </span>
      </div>

      {loading && !r ? (
        <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
          {[0, 1, 2, 3].map((i) => (
            <div key={i} className="h-20 animate-pulse rounded-xl bg-white/5" />
          ))}
        </div>
      ) : !r || !items ? (
        <div className="text-xs text-muted-foreground">
          No closed trades yet for {pair}/USDT on 1h — try a longer interval or
          relax the confidence threshold in Settings.
        </div>
      ) : (
        <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
          {items.map((it) => {
            const cls =
              it.tone === "profit"
                ? "text-profit"
                : it.tone === "loss"
                  ? "text-loss"
                  : it.tone === "gold"
                    ? "text-gold"
                    : "";
            return (
              <div
                key={it.label}
                className="rounded-xl border border-white/5 bg-background/40 p-3"
              >
                <div className="text-[10px] uppercase tracking-widest text-muted-foreground">
                  {it.label}
                </div>
                <div className={`mt-1 font-display text-2xl font-bold ${cls}`}>
                  {it.value}
                </div>
                <div className="mt-0.5 text-[10px] text-muted-foreground font-mono-data">
                  {it.sub}
                </div>
              </div>
            );
          })}
        </div>
      )}
    </section>
  );
}

/* ---------- 9. Order Book ---------- */
/** Seconds without an order-book update before the card shows a warning. */
const BOOK_STALE_SECONDS = 5;

function fmtSpreadPct(pct: number) {
  return pct < 0.001 ? "<0.001%" : `${pct.toFixed(3)}%`;
}

export function OrderBookCard({ symbol }: { symbol: string }) {
  const depth = useDepthStream(symbol, 20);
  // Guarded: if the order-book request failed, show an empty book rather
  // than crashing the whole page.
  const bids = Array.isArray(depth?.bids) ? depth.bids.slice(0, 5) : [];
  const asks = Array.isArray(depth?.asks) ? depth.asks.slice(0, 5) : [];
  const base = symbol.replace("USDT", "");

  // Re-check freshness once a second so a dead feed is noticed even when
  // no new messages arrive (that is exactly when nothing else re-renders).
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, []);
  const ageSec = depth ? Math.max(0, Math.floor((now - depth.receivedAt) / 1000)) : 0;
  const stale = !!depth && ageSec >= BOOK_STALE_SECONDS;

  // Size bars are relative to the largest order on screen, so they are
  // meaningful for every coin (BTC orders are ~1, XRP orders ~10,000).
  const maxQty = Math.max(
    0,
    ...[...asks, ...bids].map(([, q]) => parseFloat(q)).filter(Number.isFinite),
  );
  const barWidth = (q: string) =>
    maxQty > 0 ? `${Math.min(100, (parseFloat(q) / maxQty) * 100)}%` : "0%";

  const bestAsk = asks[0] ? parseFloat(asks[0][0]) : null;
  const bestBid = bids[0] ? parseFloat(bids[0][0]) : null;
  const spread = bestAsk !== null && bestBid !== null ? bestAsk - bestBid : null;
  const mid = bestAsk !== null && bestBid !== null ? (bestAsk + bestBid) / 2 : null;
  const spreadPct = spread !== null && mid ? (spread / mid) * 100 : null;

  // Same layout for both sides: price on the left, amount on the right,
  // size bar growing from the right edge.
  const row = (
    [p, q]: [string, string],
    key: string,
    side: "ask" | "bid",
  ) => (
    <div
      key={key}
      className="relative flex items-center justify-between rounded px-2 py-1"
    >
      <div
        className={
          "absolute inset-y-0 right-0 rounded " +
          (side === "ask" ? "bg-loss/10" : "bg-profit/10")
        }
        style={{ width: barWidth(q) }}
      />
      <span className={"relative " + (side === "ask" ? "text-loss" : "text-profit")}>
        {fmtNum(parseFloat(p), 2)}
      </span>
      <span className="relative text-muted-foreground">
        {fmtNum(parseFloat(q), 4)}
      </span>
    </div>
  );

  return (
    <div className="card-surface card-in flex h-full flex-col gap-3">
      <div className="flex items-center justify-between gap-2">
        <h3 className="truncate text-sm font-semibold">
          {symbol.replace("USDT", "/USDT")} Order Book
        </h3>
        {!depth ? (
          <span className="text-[10px] text-muted-foreground">Connecting…</span>
        ) : stale ? (
          <span
            className="flex shrink-0 items-center gap-1.5 whitespace-nowrap text-[10px] text-gold"
            title="The live order-book feed has stopped, so the numbers below are frozen. It reconnects automatically."
          >
            <span className="h-1.5 w-1.5 rounded-full bg-gold" />
            No updates · {ageSec}s
          </span>
        ) : (
          <span className="flex items-center gap-1.5 text-[10px] text-muted-foreground">
            <span className="h-1.5 w-1.5 rounded-full bg-profit pulse-dot" />
            Live
          </span>
        )}
      </div>
      <div
        className={
          "flex flex-col gap-0.5 text-[11px] font-mono-data transition-opacity " +
          (stale ? "opacity-40" : "")
        }
      >
        <div className="flex items-center justify-between px-2 pb-1 text-[10px] uppercase tracking-wider text-muted-foreground">
          <span>Price (USDT)</span>
          <span>Amount ({base})</span>
        </div>
        {asks
          .slice()
          .reverse()
          .map((lvl, i) => row(lvl, "a" + i, "ask"))}
        <div className="my-1 flex items-center justify-between rounded bg-white/[0.03] px-2 py-1.5 text-gold">
          <span className="text-[10px] uppercase tracking-wider text-muted-foreground">
            Spread
          </span>
          <span>
            {spread === null ? (
              "—"
            ) : (
              <>
                {fmtNum(spread, 2)}
                {spreadPct !== null && (
                  <span className="ml-1.5 text-muted-foreground">
                    ({fmtSpreadPct(spreadPct)})
                  </span>
                )}
              </>
            )}
          </span>
        </div>
        {bids.map((lvl, i) => row(lvl, "b" + i, "bid"))}
        {!depth && (
          <div className="py-4 text-center text-muted-foreground">Loading…</div>
        )}
      </div>
    </div>
  );
}

/* ---------- 10. Watchlist ---------- */
const WATCH: string[] = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT"];
const COIN_COLORS: Record<string, string> = {
  BTCUSDT: "#F7931A",
  ETHUSDT: "#627EEA",
  SOLUSDT: "#14F195",
  BNBUSDT: "#F3BA2F",
  XRPUSDT: "#23292F",
};
export function WatchlistCard({ onSelect }: { onSelect: (s: string) => void }) {
  const data = useManyTickerStream(WATCH);
  const sorted = (data ?? [])
    .slice()
    .sort(
      (a, b) =>
        parseFloat(b.priceChangePercent) - parseFloat(a.priceChangePercent),
    );
  return (
    <div className="card-surface card-in flex flex-col gap-3">
      <h3 className="text-sm font-semibold">Market Watch</h3>
      <div className="flex flex-col gap-1">
        {(data ? sorted : WATCH.map((s) => ({ symbol: s }) as Ticker24h)).map(
          (t) => (
            <WatchRow key={t.symbol} t={t} onSelect={onSelect} />
          ),
        )}
      </div>
    </div>
  );
}

function WatchRow({
  t,
  onSelect,
}: {
  t: Ticker24h;
  onSelect: (s: string) => void;
}) {
  const price = t.lastPrice ? parseFloat(t.lastPrice) : null;
  const change = t.priceChangePercent ? parseFloat(t.priceChangePercent) : null;
  const positive = (change ?? 0) >= 0;
  const spark = Array.from({ length: 12 }, (_, i) => ({
    v: (positive ? 1 : -1) * Math.sin(i * 0.7) + i * (positive ? 0.4 : -0.4),
  }));
  return (
    <button
      onClick={() => onSelect(t.symbol)}
      className="grid grid-cols-[auto_minmax(0,1fr)_auto] items-center gap-3 rounded-lg px-2 py-2 text-left hover:bg-white/5"
    >
      <span
        className="grid h-7 w-7 shrink-0 place-items-center rounded-full text-[10px] font-bold text-white"
        style={{ background: COIN_COLORS[t.symbol] ?? "#333" }}
      >
        {t.symbol.replace("USDT", "").slice(0, 3)}
      </span>
      <div className="min-w-0">
        <div className="truncate text-xs font-medium">
          {t.symbol.replace("USDT", "/USDT")}
        </div>
        <div className="font-mono-data text-[11px] text-muted-foreground">
          {price === null ? "—" : fmtUsd(price, price > 100 ? 2 : 4)}
        </div>
      </div>
      <div className="flex items-center gap-2">
        <div className="h-6 w-14">
          <ResponsiveContainer>
            <BarChart data={spark}>
              <Bar
                dataKey="v"
                fill={positive ? "#22C55E" : "#EF4444"}
                radius={1}
              />
            </BarChart>
          </ResponsiveContainer>
        </div>
        <span
          className={`w-14 text-right text-[11px] font-mono-data font-semibold ${positive ? "text-profit" : "text-loss"}`}
        >
          {change === null
            ? "—"
            : `${positive ? "+" : ""}${change.toFixed(2)}%`}
        </span>
      </div>
    </button>
  );
}

/* ---------- Live trade outcomes (persistent store + TP/SL toasts) ---------- */
/* Trade Outcomes helpers ------------------------------------------------- */

function tradeEntryTime(t: BacktestTrade): number {
  return t.signal.closeTime ?? t.signal.time + HOUR_S;
}

function fmtR(r: number): string {
  return `${r >= 0 ? "+" : ""}${r.toFixed(2)}R`;
}

const OUTCOME_META: Record<
  "TARGET" | "STOP" | "TIMEOUT",
  { label: string; short: string; Icon: typeof CheckCircle2; iconCls: string }
> = {
  TARGET: {
    label: "Take profit",
    short: "TP",
    Icon: CheckCircle2,
    iconCls: "text-profit",
  },
  STOP: {
    label: "Stop loss",
    short: "SL",
    Icon: XCircle,
    iconCls: "text-loss",
  },
  TIMEOUT: {
    label: "Expired",
    short: "Expired",
    Icon: Clock,
    iconCls: "text-muted-foreground",
  },
};

/**
 * Pop-ups when one of the paper bot's trades closes (any coin). Driven by the
 * bot's own saved trades, so a pop-up always matches what the card lists.
 * The first load only records the current state (no pop-ups for old trades).
 */
function useTradeCloseToasts() {
  const { data } = useTrades(undefined, 60_000, 200);
  const seen = useRef<Map<number, string> | null>(null);
  useEffect(() => {
    if (!data) return;
    // Settings > Paper bot > "Trade pop-ups" (per browser). Tracking continues
    // while off, so turning it back on doesn't replay old trades.
    const first = seen.current === null || !getPrefs().tradePopups;
    const prev = seen.current ?? new Map<number, string>();
    for (const t of data.all) {
      if (t.id == null) continue;
      const was = prev.get(t.id);
      if (!first && was === "OPEN" && t.status !== "OPEN") {
        const pair = t.signal.symbol.replace("USDT", "/USDT");
        const desc = `${t.signal.direction} closed at ${fmtNum(t.exitPrice, t.exitPrice > 100 ? 2 : 4)} · ${fmtR(t.rMultiple)}`;
        if (t.status === "TARGET")
          toast.success(`${pair} · Take profit hit`, { description: desc });
        else if (t.status === "STOP")
          toast.error(`${pair} · Stop loss hit`, { description: desc });
        else toast(`${pair} · Trade expired`, { description: desc });
      }
      if (!first && was === undefined && t.status === "OPEN") {
        toast(
          `${t.signal.symbol.replace("USDT", "/USDT")} · New ${t.signal.direction} trade`,
          {
            description: `Entered at ${fmtNum(t.signal.entry, t.signal.entry > 100 ? 2 : 4)} · TP ${fmtNum(t.signal.target, t.signal.target > 100 ? 2 : 4)} · SL ${fmtNum(t.signal.stop, t.signal.stop > 100 ? 2 : 4)}`,
          },
        );
      }
      prev.set(t.id, t.status);
    }
    seen.current = prev;
  }, [data]);
}

export function TradeOutcomesCard({ symbol }: { symbol: string }) {
  useTradeCloseToasts();

  // The paper bot's saved trades (PostgreSQL) are the source of truth.
  const { data, loading } = useTrades(symbol, 60_000, 500);
  const ticker = useTickerStream(symbol);
  const livePrice = ticker ? parseFloat(ticker.lastPrice) : null;
  const allClosed = data?.closed ?? [];
  const open = data?.open ?? [];
  const shown = allClosed.slice(0, 8);
  const nowMs = Date.now();

  // Counters over ALL of this coin's closed trades, not just the rows shown
  const wins = allClosed.filter((t) => t.status === "TARGET").length;
  const losses = allClosed.filter((t) => t.status === "STOP").length;
  const expired = allClosed.filter((t) => t.status === "TIMEOUT").length;
  const totalR = allClosed.reduce((sum, t) => sum + t.rMultiple, 0);
  const decided = wins + losses;
  const winRate = decided ? (wins / decided) * 100 : null;
  const pair = symbol.replace("USDT", "/USDT");

  return (
    <div className="card-surface card-in flex h-full flex-col gap-3">
      <div className="flex items-center justify-between">
        <h3 className="text-sm font-semibold">Trade Outcomes</h3>
        <Link
          to="/portfolio"
          className="group flex items-center gap-1 text-[11px] font-semibold text-gold hover:text-gold-light"
          title="All of the bot's trades, its paper account and live vs backtest"
        >
          View all{" "}
          <ArrowUpRight className="h-3 w-3 transition-transform group-hover:translate-x-0.5" />
        </Link>
      </div>
      <div className="-mt-2 text-[10px] text-muted-foreground">
        Paper bot · {pair} · live trades only
      </div>

      <div className="grid grid-cols-4 gap-2 text-center">
        {(
          [
            ["Open", open.length, "bg-white/[0.03]", ""],
            ["Wins", wins, "bg-profit/10", "text-profit"],
            ["Losses", losses, "bg-loss/10", "text-loss"],
            ["Expired", expired, "bg-white/[0.03]", "text-muted-foreground"],
          ] as const
        ).map(([label, n, bg, cls]) => (
          <div key={label} className={`rounded-lg p-2 ${bg}`}>
            <div className="text-[9px] uppercase tracking-wide text-muted-foreground">
              {label}
            </div>
            <div className={`font-mono-data text-sm font-semibold ${cls}`}>
              {n}
            </div>
          </div>
        ))}
      </div>
      {allClosed.length > 0 && (
        <div className="flex justify-between px-1 text-[11px] text-muted-foreground">
          <span>
            Total{" "}
            <span
              className={`font-mono-data font-semibold ${totalR >= 0 ? "text-profit" : "text-loss"}`}
            >
              {fmtR(totalR)}
            </span>{" "}
            over {allClosed.length} closed
          </span>
          <span title="Wins ÷ (wins + losses); expired trades not counted">
            Win rate{" "}
            <span className="font-mono-data text-white">
              {winRate == null ? "—" : `${winRate.toFixed(0)}%`}
            </span>
          </span>
        </div>
      )}

      {loading && !data && (
        <div className="py-6 text-center text-xs text-muted-foreground">
          Tracking trades…
        </div>
      )}
      {data && allClosed.length === 0 && open.length === 0 && (
        <div className="py-6 text-center text-xs text-muted-foreground">
          No paper trades for {pair} yet. The bot opens one when a new signal
          fires.
        </div>
      )}

      {open.length > 0 && (
        <div className="flex flex-col gap-1">
          <div className="mb-1 flex items-center gap-1.5 text-[10px] uppercase tracking-wider text-muted-foreground">
            <Clock className="h-3 w-3" /> Open positions
          </div>
          {open.slice(0, 3).map((t) => {
            const s = t.signal;
            const digits = s.entry > 100 ? 2 : 4;
            const r = livePrice != null ? rNow(s, livePrice) : null;
            const candles = Math.max(
              0,
              Math.floor((nowMs / 1000 - tradeEntryTime(t)) / HOUR_S),
            );
            return (
              <div
                key={t.id ?? s.time}
                className="rounded-lg px-2 py-1.5 hover:bg-white/5"
              >
                <div className="flex items-center gap-2 text-xs">
                  <span
                    className={`font-semibold ${s.direction === "BUY" ? "text-profit" : "text-loss"}`}
                  >
                    {s.direction}
                  </span>
                  <span className="flex-1 truncate font-mono-data text-muted-foreground">
                    @ {fmtNum(s.entry, digits)}
                  </span>
                  {r != null && (
                    <span
                      className={`font-mono-data font-semibold ${r >= 0 ? "text-profit" : "text-loss"}`}
                      title={`Now ${fmtNum(livePrice ?? 0, digits)}`}
                    >
                      {fmtR(r)}
                    </span>
                  )}
                </div>
                <div className="mt-1 flex flex-wrap gap-x-3 gap-y-0.5 pl-1 text-[10px] font-mono-data text-muted-foreground">
                  <span className="text-profit">
                    TP {fmtNum(s.target, digits)}
                  </span>
                  <span className="text-loss">SL {fmtNum(s.stop, digits)}</span>
                  <span>
                    Entered {fmtDateTime(tradeEntryTime(t))} · {candles}/60
                    candles
                  </span>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {shown.length > 0 && (
        <div
          className={`flex flex-col gap-1 ${open.length > 0 ? "mt-1 border-t border-white/5 pt-2" : ""}`}
        >
          <div className="mb-1 text-[10px] uppercase tracking-wider text-muted-foreground">
            Closed trades
          </div>
          {shown.map((t) => {
            const meta =
              OUTCOME_META[t.status as "TARGET" | "STOP" | "TIMEOUT"] ??
              OUTCOME_META.TIMEOUT;
            const Icon = meta.Icon;
            const r = t.rMultiple;
            const digits = t.exitPrice > 100 ? 2 : 4;
            return (
              <div
                key={t.id ?? t.signal.time}
                className="rounded-lg px-2 py-1.5 hover:bg-white/5"
              >
                <div className="flex items-center gap-2 text-xs">
                  <Icon
                    className={`h-4 w-4 shrink-0 ${meta.iconCls}`}
                    aria-label={meta.label}
                  />
                  <span
                    className={
                      t.signal.direction === "BUY" ? "text-profit" : "text-loss"
                    }
                  >
                    {t.signal.direction}
                  </span>
                  <span
                    className="flex-1 truncate font-mono-data text-muted-foreground"
                    title={`${meta.label} at ${fmtNum(t.exitPrice, digits)}`}
                  >
                    {meta.short} {fmtNum(t.exitPrice, digits)}
                  </span>
                  <span
                    className={`font-mono-data font-semibold ${r >= 0 ? "text-profit" : "text-loss"}`}
                  >
                    {fmtR(r)}
                  </span>
                </div>
                <div
                  className="mt-1 truncate pl-6 text-[10px] font-mono-data text-muted-foreground"
                  title="Entered → closed"
                >
                  {fmtDateTime(tradeEntryTime(t))} → {fmtDateTime(t.exitTime)}
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}

/* ---------- reserved for future expansion ---------- */
export const __keep = { useEffect, useState, fetchKlines };
