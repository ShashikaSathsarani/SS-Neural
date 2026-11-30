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
import type { Signal } from "@/lib/types";

import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  RadialBar,
  RadialBarChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import {
  useSignals,
  useOutcomes,
  useAnalytics,
  useTrades,
  fetchKlines,
} from "@/lib/api";
import { useTickerStream, useDepthStream, useManyTickerStream } from "@/lib/ws";
import { fmtUsd, fmtNum } from "@/lib/utils";
import type { Ticker24h } from "@/lib/types";
import { useStrategyParams } from "@/lib/params-store";
import { useEffect, useMemo, useState } from "react";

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

/* ---------- 3. Radial Activity (illustrative) ---------- */
const radialData = [
  { name: "BTC Scalping", value: 80, fill: "#C9A96E" },
  { name: "ETH Swing", value: 65, fill: "#E8C99A" },
  { name: "SOL Momentum", value: 45, fill: "#8892A4" },
];
export function RadialActivityCard() {
  return (
    <div className="card-surface card-in flex flex-col gap-2">
      <div className="flex items-center justify-between">
        <h3 className="text-sm font-semibold">Strategy Activity</h3>
        <span className="text-[10px] font-medium uppercase tracking-wider text-muted-foreground">
          30d
        </span>
      </div>
      <div className="h-52">
        <ResponsiveContainer>
          <RadialBarChart
            innerRadius="30%"
            outerRadius="100%"
            data={radialData}
            startAngle={90}
            endAngle={-270}
          >
            <RadialBar
              background={{ fill: "rgba(255,255,255,0.04)" }}
              dataKey="value"
              cornerRadius={10}
            />
          </RadialBarChart>
        </ResponsiveContainer>
      </div>
      <div className="mt-2 flex flex-col gap-1.5">
        {radialData.map((d) => (
          <div
            key={d.name}
            className="flex items-center justify-between text-xs"
          >
            <div className="flex items-center gap-2">
              <span
                className="h-2 w-2 rounded-full"
                style={{ background: d.fill }}
              />
              <span className="text-muted-foreground">{d.name}</span>
            </div>
            <span className="font-mono-data font-semibold">{d.value}%</span>
          </div>
        ))}
      </div>
    </div>
  );
}

/* ---------- 5. Signal Feed (backend /api/signals) ---------- */
export function SignalCard({ symbol }: { symbol: string }) {
  const params = useStrategyParams();
  const { data, loading } = useSignals(symbol, "1h", params, 600);
  const latest = data?.latest ?? null;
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
                    <span>Entry Date &amp; Time</span>
                    <span className="text-gold">Live</span>
                  </div>
                  <div className="font-mono-data text-xs font-semibold text-white">
                    {new Date(latest.time * 1000).toLocaleString(undefined, {
                      year: "numeric",
                      month: "short",
                      day: "numeric",
                      hour: "2-digit",
                      minute: "2-digit",
                      second: "2-digit",
                      hour12: false,
                    })}
                  </div>
                </div>
              </>
            ) : (
              <div className="mt-3 flex flex-col gap-2 text-xs text-muted-foreground">
                <p>
                  No qualified crossover yet — waiting for a confirmed setup.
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
        {recent.map((s, i) => (
          <div
            key={i}
            className="flex items-center justify-between rounded-lg px-2 py-1.5 text-xs hover:bg-white/5"
          >
            <span className="font-mono-data text-muted-foreground">
              {new Date(s.time * 1000).toLocaleTimeString()}
            </span>
            <span>{s.symbol.replace("USDT", "/USDT")}</span>
            <span
              className={s.direction === "BUY" ? "text-profit" : "text-loss"}
            >
              {s.direction}
            </span>
            <span className="font-mono-data text-gold">{s.confidence}%</span>
          </div>
        ))}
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

/* ---------- 7. Strategies (illustrative) ---------- */
const strategies = [
  {
    icon: Target,
    name: "BTC Scalping",
    trades: "15/24",
    wr: "80%",
    pnl: "+$2,840",
  },
  {
    icon: TrendingUp,
    name: "ETH Swing",
    trades: "6/8",
    wr: "75%",
    pnl: "+$1,920",
  },
  { icon: Zap, name: "SOL Momentum", trades: "12/20", wr: "60%", pnl: "+$890" },
  {
    icon: Repeat,
    name: "Mean Reversion",
    trades: "8/14",
    wr: "57%",
    pnl: "+$420",
  },
];
export function StrategiesCard() {
  return (
    <div className="card-surface card-in flex h-full flex-col gap-3">
      <h3 className="text-sm font-semibold">Strategies</h3>
      <div className="flex flex-col gap-2">
        {strategies.map((s) => (
          <div
            key={s.name}
            className="flex items-center gap-3 rounded-xl border bg-background/40 p-3 hover:border-gold/30 transition"
          >
            <div className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-gold/10">
              <s.icon className="h-4 w-4 text-gold" />
            </div>
            <div className="min-w-0 flex-1">
              <div className="truncate text-sm font-medium">{s.name}</div>
              <div className="text-[11px] text-muted-foreground font-mono-data">
                {s.trades} · WR {s.wr}
              </div>
            </div>
            <span className="rounded-full bg-profit/10 px-2 py-1 text-[11px] font-semibold text-profit font-mono-data">
              {s.pnl}
            </span>
          </div>
        ))}
      </div>
      <div className="mt-1 text-[10px] text-muted-foreground">
        Illustrative placeholders — real per-strategy stats come with
        multi-strategy support.
      </div>
    </div>
  );
}

/* ---------- 8. Equity Curve (real backend data) ---------- */
export function EquityCurveCard({
  equity,
  totalReturnPct,
}: {
  equity?: { time: number; equity: number }[];
  totalReturnPct?: number;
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
      <div className="flex items-center justify-between">
        <h3 className="text-sm font-semibold">Strategy Equity Curve</h3>
        <span className={`text-xs font-mono-data ${retTone}`}>
          {ret >= 0 ? "+" : ""}
          {ret.toFixed(1)}%
        </span>
      </div>
      <div className="h-56">
        {rows.length === 0 ? (
          <div className="grid h-full place-items-center text-xs text-muted-foreground">
            Running backtest…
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
                tickFormatter={(v) => `$${(v / 1000).toFixed(0)}k`}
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

/* ---------- 8c. Live equity (single-symbol analytics) ---------- */
export function LiveEquityCard({ symbol }: { symbol: string }) {
  const params = useStrategyParams();
  const { data, loading } = useAnalytics([symbol], "1h", params, 600);
  const report = data?.perSymbol?.find((r) => r.symbol === symbol) ?? null;
  if (loading && !report) {
    return (
      <div className="card-surface card-in flex flex-col gap-3">
        <div className="flex items-center justify-between">
          <h3 className="text-sm font-semibold">Strategy Equity Curve</h3>
          <span className="text-xs text-muted-foreground">Backtesting…</span>
        </div>
        <div className="h-56 animate-pulse rounded bg-white/5" />
      </div>
    );
  }
  return (
    <EquityCurveCard
      equity={report?.result?.equity}
      totalReturnPct={report?.result?.totalReturnPct}
    />
  );
}

/* ---------- 8d. Backtest metrics row (single-symbol analytics) ---------- */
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

/* ---------- legacy alias (kept so /portfolio still compiles) ---------- */
export function BacktestMetricsRow({ symbol }: { symbol: string }) {
  return <PerformanceSummaryCard symbol={symbol} className="lg:col-span-12" />;
}

/* ---------- 9. Order Book ---------- */
export function OrderBookCard({ symbol }: { symbol: string }) {
  const depth = useDepthStream(symbol, 20);
  const bids = depth?.bids.slice(0, 5) ?? [];
  const asks = depth?.asks.slice(0, 5) ?? [];
  const spread =
    depth && depth.asks[0] && depth.bids[0]
      ? parseFloat(depth.asks[0][0]) - parseFloat(depth.bids[0][0])
      : null;
  return (
    <div className="card-surface card-in flex h-full flex-col gap-3">
      <h3 className="text-sm font-semibold">
        {symbol.replace("USDT", "/USDT")} Order Book
      </h3>
      <div className="flex flex-col gap-0.5 text-[11px] font-mono-data">
        {asks
          .slice()
          .reverse()
          .map(([p, q], i) => (
            <div
              key={"a" + i}
              className="relative flex items-center justify-between rounded px-2 py-1"
            >
              <div
                className="absolute inset-y-0 right-0 bg-loss/10"
                style={{ width: `${Math.min(100, parseFloat(q) * 8)}%` }}
              />
              <span className="relative text-muted-foreground">
                {fmtNum(parseFloat(q), 4)}
              </span>
              <span className="relative text-loss">
                {fmtNum(parseFloat(p), 2)}
              </span>
            </div>
          ))}
        <div className="my-1 flex items-center justify-between rounded bg-white/[0.03] px-2 py-1.5 text-gold">
          <span className="text-[10px] uppercase tracking-wider text-muted-foreground">
            Spread
          </span>
          <span>{spread === null ? "—" : fmtNum(spread, 2)}</span>
        </div>
        {bids.map(([p, q], i) => (
          <div
            key={"b" + i}
            className="relative flex items-center justify-between rounded px-2 py-1"
          >
            <div
              className="absolute inset-y-0 left-0 bg-profit/10"
              style={{ width: `${Math.min(100, parseFloat(q) * 8)}%` }}
            />
            <span className="relative text-profit">
              {fmtNum(parseFloat(p), 2)}
            </span>
            <span className="relative text-muted-foreground">
              {fmtNum(parseFloat(q), 4)}
            </span>
          </div>
        ))}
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
export function TradeOutcomesCard({ symbol }: { symbol: string }) {
  // The toast hook still watches the rolling backtest for live transitions.
  const params = useStrategyParams();
  useOutcomes(symbol, "1h", params, 600);

  // The persistent store is the source of truth for the trade feed — it never loses closed trades.
  const { data, loading } = useTrades(symbol, 60_000, 500);
  const closed = (data?.closed ?? []).slice(0, 8);
  const open = data?.open ?? [];

  return (
    <div className="card-surface card-in flex h-full flex-col gap-3">
      <div className="flex items-center justify-between">
        <h3 className="text-sm font-semibold">Trade Outcomes</h3>
        <Link
          to="/analytics"
          className="group flex items-center gap-1 text-[11px] font-semibold text-gold hover:text-gold-light"
        >
          Full summary{" "}
          <ArrowUpRight className="h-3 w-3 transition-transform group-hover:translate-x-0.5" />
        </Link>
      </div>

      <div className="grid grid-cols-3 gap-2 text-center">
        <div className="rounded-lg bg-white/[0.03] p-2">
          <div className="text-[9px] uppercase tracking-wide text-muted-foreground">
            Open
          </div>
          <div className="font-mono-data text-sm font-semibold">
            {open.length}
          </div>
        </div>
        <div className="rounded-lg bg-profit/10 p-2">
          <div className="text-[9px] uppercase tracking-wide text-muted-foreground">
            Wins
          </div>
          <div className="font-mono-data text-sm font-semibold text-profit">
            {closed.filter((t) => t.status === "TARGET").length}
          </div>
        </div>
        <div className="rounded-lg bg-loss/10 p-2">
          <div className="text-[9px] uppercase tracking-wide text-muted-foreground">
            Losses
          </div>
          <div className="font-mono-data text-sm font-semibold text-loss">
            {closed.filter((t) => t.status === "STOP").length}
          </div>
        </div>
      </div>

      {loading && closed.length === 0 && (
        <div className="py-6 text-center text-xs text-muted-foreground">
          Tracking trades…
        </div>
      )}
      {!loading && closed.length === 0 && (
        <div className="py-6 text-center text-xs text-muted-foreground">
          No resolved trades for {symbol.replace("USDT", "/USDT")} yet.
        </div>
      )}

      <div className="flex flex-col gap-1">
        {closed.map((t, i) => {
          const win = t.status === "TARGET";
          const Icon = win ? CheckCircle2 : XCircle;
          const tone = win ? "text-profit" : "text-loss";
          const r = t.rMultiple;
          const digits = t.exitPrice > 100 ? 2 : 4;
          return (
            <div key={i} className="rounded-lg px-2 py-1.5 hover:bg-white/5">
              <div className="flex items-center gap-2 text-xs">
                <Icon className={`h-4 w-4 shrink-0 ${tone}`} />
                <span
                  className={
                    t.signal.direction === "BUY" ? "text-profit" : "text-loss"
                  }
                >
                  {t.signal.direction}
                </span>
                <span className="flex-1 truncate font-mono-data text-muted-foreground">
                  {fmtNum(t.exitPrice, digits)}
                </span>
                <span className={`font-mono-data font-semibold ${tone}`}>
                  {r >= 0 ? "+" : ""}
                  {r.toFixed(2)}R
                </span>
              </div>
              <div className="mt-1 flex items-center justify-between pl-6 text-[10px] text-muted-foreground font-mono-data">
                <span>
                  Entry{" "}
                  {new Date(t.signal.time * 1000).toLocaleDateString(
                    undefined,
                    {
                      month: "short",
                      day: "numeric",
                      hour: "2-digit",
                      minute: "2-digit",
                    },
                  )}
                </span>
                <span>
                  Exit{" "}
                  {new Date(t.exitTime * 1000).toLocaleDateString(undefined, {
                    month: "short",
                    day: "numeric",
                    hour: "2-digit",
                    minute: "2-digit",
                  })}
                </span>
              </div>
            </div>
          );
        })}
      </div>

      {open.length > 0 && (
        <div className="mt-1 flex flex-col gap-1 border-t border-white/5 pt-2">
          <div className="mb-1 flex items-center gap-1.5 text-[10px] uppercase tracking-wider text-muted-foreground">
            <Clock className="h-3 w-3" /> Open positions
          </div>
          {open.slice(0, 3).map((t, i) => {
            const digits = t.exitPrice > 100 ? 2 : 4;
            return (
              <div key={i} className="rounded-lg px-2 py-1.5 hover:bg-white/5">
                <div className="flex items-center gap-2 text-xs">
                  <span
                    className={`font-semibold ${t.signal.direction === "BUY" ? "text-profit" : "text-loss"}`}
                  >
                    {t.signal.direction}
                  </span>
                  <span className="flex-1 truncate font-mono-data text-muted-foreground">
                    @ {fmtNum(t.exitPrice, digits)}
                  </span>
                  <span className="rounded bg-gold/10 px-1.5 py-0.5 text-[10px] font-semibold text-gold">
                    TP {fmtNum(t.signal.target, digits)}
                  </span>
                </div>
                <div className="mt-1 pl-6 text-[10px] text-muted-foreground font-mono-data">
                  Opened{" "}
                  {new Date(t.signal.time * 1000).toLocaleDateString(
                    undefined,
                    {
                      month: "short",
                      day: "numeric",
                      hour: "2-digit",
                      minute: "2-digit",
                    },
                  )}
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
