import { createFileRoute } from "@tanstack/react-router";
import { useState } from "react";
import { Sidebar } from "@/components/Sidebar";
import { TopNav } from "@/components/TopNav";
import { EquityCurveCard } from "@/components/cards";
import { useAnalytics } from "@/lib/api";
import { useStrategyParams } from "@/lib/params-store";
import type { StrategySummary, BacktestTrade } from "@/lib/types";
import type { SymbolReport } from "@/lib/api";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  CheckCircle2,
  XCircle,
  Clock,
  Activity,
  Target as TargetIcon,
  Gauge,
} from "lucide-react";

export const Route = createFileRoute("/analytics")({
  component: AnalyticsPage,
});

const SYMBOLS = [
  "BTCUSDT",
  "ETHUSDT",
  "SOLUSDT",
  "BNBUSDT",
  "XRPUSDT",
] as const;
const INTERVALS = ["15m", "1h", "4h", "1d"] as const;

function AnalyticsPage() {
  const [interval, setInterval] = useState<string>("1h");
  const params = useStrategyParams();
  const { data, loading } = useAnalytics([...SYMBOLS], interval, params, 600);
  const summary = data?.summary;
  const perSymbol = data?.perSymbol ?? [];
  const trades = data?.trades ?? [];
  // With a R:R target, wins of +R:R and losses of -1R break even at 1/(1+R:R).
  const breakEven = 100 / (1 + params.rrRatio);

  return (
    <div className="flex min-h-screen w-full">
      <Sidebar />
      <div className="min-w-0 flex-1">
        <TopNav />
        <main className="grid grid-cols-1 gap-4 px-6 pb-8 lg:grid-cols-12">
          <div className="card-surface card-in lg:col-span-12">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h1 className="font-display text-xl font-bold">
                  Strategy Analytics
                </h1>
                <p className="mt-1 text-xs text-muted-foreground">
                  Backtest on the last 600 closed candles of {SYMBOLS.length}{" "}
                  symbols · EMA/RSI/MACD engine · {params.rrRatio}:1 R:R ·
                  ATR-sized stops · trades expire after 60 candles · computed
                  live by the Python backend. Statistics use closed trades
                  (TP, SL and expired); open trades are listed but not
                  counted.
                </p>
              </div>
              <div className="flex items-center gap-1 rounded-lg border bg-background/40 p-1">
                {INTERVALS.map((iv) => (
                  <button
                    key={iv}
                    onClick={() => setInterval(iv)}
                    className={`rounded-md px-2.5 py-1 text-xs font-medium transition ${
                      interval === iv
                        ? "bg-gold text-primary-foreground"
                        : "text-muted-foreground hover:text-white"
                    }`}
                  >
                    {iv}
                  </button>
                ))}
              </div>
            </div>
          </div>

          {loading && !summary && (
            <div className="card-surface card-in lg:col-span-12 py-12 text-center text-sm text-muted-foreground">
              Backtesting {SYMBOLS.length} symbols on {interval}…
            </div>
          )}

          {!loading && !summary && (
            <div className="card-surface card-in lg:col-span-12 py-12 text-center text-sm text-muted-foreground">
              No qualifying trades across these symbols on {interval}. Try
              another timeframe or relax the confidence threshold in Settings.
            </div>
          )}

          {summary && (
            <>
              <StatCard
                label="Trades"
                value={String(summary.trades)}
                hint={`${summary.open} open · ${summary.closed} closed`}
              />
              <StatCard
                label="Win Rate"
                value={`${summary.winRate.toFixed(1)}%`}
                hint={`break-even ≈ ${breakEven.toFixed(0)}% at ${params.rrRatio}:1 · TP ${summary.wins} · SL ${summary.losses} · exp. ${summary.timeouts}`}
                tone={
                  summary.closed === 0
                    ? undefined
                    : summary.winRate >= breakEven
                      ? "profit"
                      : "loss"
                }
              />
              <StatCard
                label="Profit Factor"
                value={
                  summary.profitFactor === null
                    ? "—"
                    : summary.profitFactor === Infinity
                      ? "∞"
                      : summary.profitFactor.toFixed(2)
                }
                hint={
                  summary.profitFactor === null
                    ? "no data"
                    : summary.profitFactor >= 1
                      ? "profitable"
                      : "unprofitable"
                }
                tone={
                  summary.profitFactor === null
                    ? undefined
                    : summary.profitFactor >= 1
                      ? "profit"
                      : "loss"
                }
              />
              <StatCard
                label="Expectancy"
                value={`${summary.expectancyR >= 0 ? "+" : ""}${summary.expectancyR.toFixed(2)}R`}
                hint="average R per closed trade"
                tone={summary.expectancyR >= 0 ? "profit" : "loss"}
              />
              <StatCard
                label="Avg Win"
                value={`+${summary.avgWinR.toFixed(2)}R`}
                tone="profit"
              />
              <StatCard
                label="Avg Loss"
                value={`${summary.avgLossR.toFixed(2)}R`}
                tone="loss"
              />
              <StatCard
                label="Best Trade"
                value={`+${summary.bestTradeR.toFixed(2)}R`}
                tone="profit"
              />
              <StatCard
                label="Worst Trade"
                value={`${summary.worstTradeR.toFixed(2)}R`}
                tone="loss"
              />
              <StatCard
                label="Max Win Streak"
                value={String(summary.maxWinStreak)}
                tone="gold"
              />
              <StatCard
                label="Max Loss Streak"
                value={String(summary.maxLossStreak)}
                tone="loss"
              />

              <div className="card-surface card-in lg:col-span-12">
                <div className="mb-3 flex items-center gap-2">
                  <Activity className="h-4 w-4 text-gold" />
                  <h3 className="text-sm font-semibold">
                    Per-symbol performance
                  </h3>
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[640px] text-left text-sm">
                    <thead className="text-[11px] uppercase tracking-wider text-muted-foreground">
                      <tr className="border-b">
                        <th className="py-2 pr-4">Symbol</th>
                        <th className="py-2 pr-4 text-right">Trades</th>
                        <th className="py-2 pr-4 text-right">Win Rate</th>
                        <th className="py-2 pr-4 text-right">Total R</th>
                        <th className="py-2 pr-4 text-right">Avg R</th>
                        <th className="py-2 pr-4 text-right">TP / SL / Exp.</th>
                        <th className="py-2 pr-4 text-right">Open</th>
                      </tr>
                    </thead>
                    <tbody>
                      {perSymbol.map((r) => (
                        <PerSymbolRow key={r.symbol} r={r} />
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>

              <div className="lg:col-span-12">
                <EquityCurveCard
                  equity={data?.portfolio?.equity}
                  totalReturnPct={data?.portfolio?.totalReturnPct}
                  subtitle={`All ${SYMBOLS.length} symbols combined · $10,000 start · 2% risk per trade · ${data?.portfolio?.closedTrades ?? 0} closed trades in the order they closed${
                    data?.portfolio
                      ? ` · max drawdown ${data.portfolio.maxDrawdownPct.toFixed(1)}%`
                      : ""
                  }`}
                />
              </div>

              <div className="grid grid-cols-1 gap-4 lg:col-span-12 lg:grid-cols-2">
                <div className="card-surface card-in">
                  <div className="mb-3 flex items-center gap-2">
                    <TargetIcon className="h-4 w-4 text-gold" />
                    <h3 className="text-sm font-semibold">Trade outcomes</h3>
                  </div>
                  <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                    <div className="h-52">
                      <ResponsiveContainer>
                        <PieChart>
                          <Pie
                            data={[
                              {
                                name: "Take Profit",
                                value: summary.outcomeCounts.TARGET,
                                color: "#22C55E",
                              },
                              {
                                name: "Stop Loss",
                                value: summary.outcomeCounts.STOP,
                                color: "#EF4444",
                              },
                              {
                                name: "Expired",
                                value: summary.outcomeCounts.TIMEOUT,
                                color: "#8892A4",
                              },
                              {
                                name: "Open",
                                value: summary.outcomeCounts.OPEN,
                                color: "#C9A96E",
                              },
                            ].filter((d) => d.value > 0)}
                            dataKey="value"
                            nameKey="name"
                            innerRadius={55}
                            outerRadius={85}
                            paddingAngle={2}
                          >
                            {[
                              {
                                name: "Take Profit",
                                value: summary.outcomeCounts.TARGET,
                                color: "#22C55E",
                              },
                              {
                                name: "Stop Loss",
                                value: summary.outcomeCounts.STOP,
                                color: "#EF4444",
                              },
                              {
                                name: "Expired",
                                value: summary.outcomeCounts.TIMEOUT,
                                color: "#8892A4",
                              },
                              {
                                name: "Open",
                                value: summary.outcomeCounts.OPEN,
                                color: "#C9A96E",
                              },
                            ]
                              .filter((d) => d.value > 0)
                              .map((d, i) => (
                                <Cell key={i} fill={d.color} />
                              ))}
                          </Pie>
                          <Tooltip
                            contentStyle={{
                              background: "#111827",
                              border: "1px solid rgba(255,255,255,0.06)",
                              borderRadius: 12,
                              fontSize: 12,
                            }}
                            formatter={(v, n) => [`${v} trades`, n]}
                          />
                        </PieChart>
                      </ResponsiveContainer>
                    </div>
                    <div className="flex flex-col gap-2 self-center text-xs">
                      <Legend
                        color="#22C55E"
                        label={`Take Profit (${summary.outcomeCounts.TARGET})`}
                      />
                      <Legend
                        color="#EF4444"
                        label={`Stop Loss (${summary.outcomeCounts.STOP})`}
                      />
                      <Legend
                        color="#8892A4"
                        label={`Expired after 60 candles (${summary.outcomeCounts.TIMEOUT})`}
                      />
                      <Legend
                        color="#C9A96E"
                        label={`Open, still running (${summary.outcomeCounts.OPEN})`}
                      />
                    </div>
                  </div>
                </div>

                <div className="card-surface card-in">
                  <div className="mb-3 flex items-center gap-2">
                    <Gauge className="h-4 w-4 text-gold" />
                    <h3 className="text-sm font-semibold">
                      R-multiple distribution{" "}
                      <span className="font-normal text-muted-foreground">
                        · closed trades
                      </span>
                    </h3>
                  </div>
                  <div className="h-64">
                    <ResponsiveContainer>
                      <BarChart
                        data={summary.rBuckets}
                        margin={{ top: 10, right: 10, left: 0, bottom: 0 }}
                      >
                        <CartesianGrid
                          stroke="rgba(255,255,255,0.04)"
                          vertical={false}
                        />
                        <XAxis
                          dataKey="bucket"
                          tick={{ fill: "#8892A4", fontSize: 9 }}
                          axisLine={false}
                          tickLine={false}
                          angle={-12}
                          textAnchor="end"
                          height={48}
                        />
                        <YAxis
                          tick={{ fill: "#8892A4", fontSize: 10 }}
                          axisLine={false}
                          tickLine={false}
                          width={32}
                          allowDecimals={false}
                        />
                        <Tooltip
                          contentStyle={{
                            background: "#111827",
                            border: "1px solid rgba(255,255,255,0.06)",
                            borderRadius: 12,
                            fontSize: 12,
                          }}
                          formatter={(v) => [`${v} trades`, "Count"]}
                        />
                        <Bar dataKey="count" radius={[4, 4, 0, 0]}>
                          {summary.rBuckets.map((b, i) => (
                            <Cell
                              key={i}
                              fill={
                                b.bucket.includes("-") ||
                                b.bucket === "0R..0.5R"
                                  ? "#EF4444"
                                  : "#22C55E"
                              }
                              fillOpacity={b.bucket === "0R..0.5R" ? 0.5 : 1}
                            />
                          ))}
                        </Bar>
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                </div>
              </div>

              <div className="card-surface card-in lg:col-span-12">
                <div className="mb-3 flex items-center gap-2">
                  <Gauge className="h-4 w-4 text-gold" />
                  <div>
                    <h3 className="text-sm font-semibold">
                      Confidence calibration
                    </h3>
                    <p className="text-[11px] text-muted-foreground">
                      Does higher confidence actually produce a higher win
                      rate? Bars are the win rate (closed trades with R &gt; 0)
                      per confidence band; hover to see how many closed trades
                      landed there.
                    </p>
                  </div>
                </div>
                <div className="h-72">
                  <ResponsiveContainer>
                    <BarChart
                      data={summary.confidenceBands}
                      margin={{ top: 10, right: 20, left: 0, bottom: 0 }}
                    >
                      <CartesianGrid
                        stroke="rgba(255,255,255,0.04)"
                        vertical={false}
                      />
                      <XAxis
                        dataKey="band"
                        tick={{ fill: "#8892A4", fontSize: 11 }}
                        axisLine={false}
                        tickLine={false}
                      />
                      <YAxis
                        domain={[0, 100]}
                        tick={{ fill: "#8892A4", fontSize: 10 }}
                        axisLine={false}
                        tickLine={false}
                        width={40}
                        tickFormatter={(v) => `${v}%`}
                      />
                      <Tooltip
                        contentStyle={{
                          background: "#111827",
                          border: "1px solid rgba(255,255,255,0.06)",
                          borderRadius: 12,
                          fontSize: 12,
                        }}
                        formatter={(
                          v,
                          n,
                          p: { payload?: { trades?: number } },
                        ) => {
                          const payload = p?.payload ?? { trades: 0 };
                          return n === "winRate"
                            ? [`${Number(v).toFixed(1)}%`, "Win rate"]
                            : [`${payload.trades ?? 0} trades`, "Trades"];
                        }}
                      />
                      <Bar
                        dataKey="winRate"
                        radius={[4, 4, 0, 0]}
                        maxBarSize={80}
                      >
                        {summary.confidenceBands.map((b, i) => (
                          <Cell
                            key={i}
                            fill={b.winRate >= breakEven ? "#22C55E" : "#EF4444"}
                            fillOpacity={b.trades === 0 ? 0.25 : 1}
                          />
                        ))}
                      </Bar>
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </div>

              <div className="card-surface card-in lg:col-span-12">
                <div className="mb-3 flex items-center gap-2">
                  <CheckCircle2 className="h-4 w-4 text-gold" />
                  <h3 className="text-sm font-semibold">Trade ledger</h3>
                  <span className="text-xs text-muted-foreground">
                    {trades.length} trades
                  </span>
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[920px] text-left text-sm">
                    <thead className="text-[11px] uppercase tracking-wider text-muted-foreground">
                      <tr className="border-b">
                        <th className="py-2 pr-4">Entered</th>
                        <th className="py-2 pr-4">Exited</th>
                        <th className="py-2 pr-4">Symbol</th>
                        <th className="py-2 pr-4">Dir</th>
                        <th className="py-2 pr-4 text-right">Entry</th>
                        <th className="py-2 pr-4 text-right">Exit</th>
                        <th className="py-2 pr-4 text-right">TP</th>
                        <th className="py-2 pr-4 text-right">SL</th>
                        <th className="py-2 pr-4 text-right">Conf.</th>
                        <th className="py-2 pr-4 text-right">Status</th>
                        <th className="py-2 pr-4 text-right">R</th>
                      </tr>
                    </thead>
                    <tbody>
                      {trades
                        .slice()
                        .sort((a, b) => b.signal.time - a.signal.time)
                        .slice(0, 100)
                        .map((t, i) => (
                          <LedgerRow key={i} t={t} />
                        ))}
                    </tbody>
                  </table>
                  {trades.length > 100 && (
                    <div className="py-3 text-center text-xs text-muted-foreground">
                      Showing latest 100 of {trades.length} trades.
                    </div>
                  )}
                </div>
              </div>
            </>
          )}
        </main>
      </div>
    </div>
  );
}

function PerSymbolRow({ r }: { r: SymbolReport }) {
  if (!r.summary) {
    return (
      <tr className="border-b border-white/5 last:border-0 text-xs text-muted-foreground">
        <td className="py-3 pr-4 font-medium text-white">
          {r.symbol.replace("USDT", "/USDT")}
        </td>
        <td colSpan={6} className={`py-3 pr-4 ${r.error ? "text-loss" : ""}`}>
          {r.error ? "Binance error: no data for this symbol" : "No qualifying signals"}
        </td>
      </tr>
    );
  }
  const s = r.summary;
  const st = s.perSymbol.find((p) => p.symbol === r.symbol);
  const totalR = st?.totalR ?? 0;
  const hasClosed = (st?.closed ?? 0) > 0;
  return (
    <tr className="border-b border-white/5 last:border-0 hover:bg-white/[0.02]">
      <td className="py-3 pr-4 font-medium">
        {r.symbol.replace("USDT", "/USDT")}
      </td>
      <td className="py-3 pr-4 text-right font-mono-data">{s.trades}</td>
      <td className="py-3 pr-4 text-right font-mono-data">
        {hasClosed ? (
          <span className={totalR >= 0 ? "text-profit" : "text-loss"}>
            {s.winRate.toFixed(0)}%
          </span>
        ) : (
          <span className="text-muted-foreground">—</span>
        )}
      </td>
      <td
        className={`py-3 pr-4 text-right font-mono-data ${totalR >= 0 ? "text-profit" : "text-loss"}`}
      >
        {totalR >= 0 ? "+" : ""}
        {totalR.toFixed(2)}
      </td>
      <td className="py-3 pr-4 text-right font-mono-data text-muted-foreground">
        {(st?.avgR ?? 0).toFixed(2)}
      </td>
      <td className="py-3 pr-4 text-right font-mono-data">
        <span className="text-profit">{st?.tp ?? s.wins}</span>
        <span className="text-muted-foreground"> / </span>
        <span className="text-loss">{st?.sl ?? s.losses}</span>
        <span className="text-muted-foreground"> / {st?.expired ?? s.timeouts}</span>
      </td>
      <td className="py-3 pr-4 text-right font-mono-data text-gold">
        {st?.open ?? s.open}
      </td>
    </tr>
  );
}

function LedgerRow({ t }: { t: BacktestTrade }) {
  const icon =
    t.status === "TARGET" ? (
      <CheckCircle2 className="inline h-3.5 w-3.5 text-profit" />
    ) : t.status === "STOP" ? (
      <XCircle className="inline h-3.5 w-3.5 text-loss" />
    ) : t.status === "OPEN" ? (
      <Clock className="inline h-3.5 w-3.5 text-gold" />
    ) : (
      <Clock className="inline h-3.5 w-3.5 text-muted-foreground" />
    );
  const label =
    t.status === "TARGET"
      ? "tp"
      : t.status === "STOP"
        ? "sl"
        : t.status === "OPEN"
          ? "open"
          : "expired";
  const isOpen = t.status === "OPEN";
  const digits = t.signal.entry > 100 ? 2 : 4;
  return (
    <tr className="border-b border-white/5 last:border-0 hover:bg-white/[0.02]">
      <td className="py-2.5 pr-4 font-mono-data text-xs text-muted-foreground">
        {fmtDateTime(t.signal.closeTime ?? t.signal.time)}
      </td>
      <td className="py-2.5 pr-4 font-mono-data text-xs text-muted-foreground">
        {isOpen ? "—" : fmtDateTime(t.exitTime)}
      </td>
      <td className="py-2.5 pr-4">
        {t.signal.symbol.replace("USDT", "/USDT")}
      </td>
      <td
        className={`py-2.5 pr-4 ${t.signal.direction === "BUY" ? "text-profit" : "text-loss"}`}
      >
        {t.signal.direction}
      </td>
      <td className="py-2.5 pr-4 text-right font-mono-data">
        {t.signal.entry.toFixed(digits)}
      </td>
      <td className="py-2.5 pr-4 text-right font-mono-data">
        {isOpen ? "—" : t.exitPrice.toFixed(digits)}
      </td>
      <td className="py-2.5 pr-4 text-right font-mono-data text-profit">
        {t.signal.target.toFixed(digits)}
      </td>
      <td className="py-2.5 pr-4 text-right font-mono-data text-loss">
        {t.signal.stop.toFixed(digits)}
      </td>
      <td className="py-2.5 pr-4 text-right font-mono-data text-gold">
        {t.signal.confidence}%
      </td>
      <td className="py-2.5 pr-4 text-right">
        {icon}{" "}
        <span className="ml-1 text-[10px] uppercase tracking-wider text-muted-foreground">
          {label}
        </span>
      </td>
      <td
        className={`py-2.5 pr-4 text-right font-mono-data ${isOpen ? "text-muted-foreground" : "font-semibold"} ${!isOpen && t.rMultiple > 0 ? "text-profit" : !isOpen && t.rMultiple < 0 ? "text-loss" : ""}`}
        title={isOpen ? "Still running: R at the latest close, not final" : undefined}
      >
        {isOpen && "now "}
        {t.rMultiple >= 0 ? "+" : ""}
        {t.rMultiple.toFixed(2)}R
      </td>
    </tr>
  );
}

function StatCard({
  label,
  value,
  hint,
  tone,
}: {
  label: string;
  value: string;
  hint?: string;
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
    <div className="card-surface card-hover card-in flex flex-col gap-1 lg:col-span-3 md:col-span-3">
      <div className="text-[10px] uppercase tracking-widest text-muted-foreground">
        {label}
      </div>
      <div className={`font-display text-2xl font-bold ${cls}`}>{value}</div>
      {hint && (
        <div className="text-[10px] text-muted-foreground font-mono-data">
          {hint}
        </div>
      )}
    </div>
  );
}

function Legend({ color, label }: { color: string; label: string }) {
  return (
    <div className="flex items-center gap-2">
      <span className="h-2.5 w-2.5 rounded-sm" style={{ background: color }} />
      <span className="text-muted-foreground">{label}</span>
    </div>
  );
}

/** "Dec 1, 16:30" in local time (unix seconds in). */
function fmtDateTime(sec: number) {
  return new Date(sec * 1000).toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

// referencing StrategySummary to keep TS happy on the import surface
export type { StrategySummary };
