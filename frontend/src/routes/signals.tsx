import { createFileRoute } from "@tanstack/react-router";
import { useEffect, useState } from "react";
import { Sidebar } from "@/components/Sidebar";
import { TopNav } from "@/components/TopNav";
import { MLPredictionCard } from "@/components/MLPredictionCard";
import { MLPerformanceCard } from "@/components/MLPerformanceCard";
import { useSignals, fetchSignals } from "@/lib/api";
import { useStrategyParams } from "@/lib/params-store";

export const Route = createFileRoute("/signals")({
  component: SignalsPage,
});

const SYMBOLS = [
  "BTCUSDT",
  "ETHUSDT",
  "SOLUSDT",
  "BNBUSDT",
  "XRPUSDT",
] as const;

function SignalsPage() {
  const [symbol, setSymbol] = useState<string>("BTCUSDT");
  const [interval, setInterval] = useState<string>("1h");
  const params = useStrategyParams();
  const { data, loading } = useSignals(symbol, interval, params, 600);
  const signals = data?.signals ?? [];

  // Pre-load counts across all symbols so the tiles above are informative.
  const [counts, setCounts] = useState<Record<string, number>>({});
  useEffect(() => {
    let alive = true;
    (async () => {
      const out: Record<string, number> = {};
      await Promise.all(
        SYMBOLS.map(async (s) => {
          if (s === symbol) {
            out[s] = signals.length;
            return;
          }
          try {
            const r = await fetchSignals(s, interval, params, 600);
            out[s] = r.signals.length;
          } catch {
            out[s] = 0;
          }
        }),
      );
      if (alive) setCounts(out);
    })();
    return () => {
      alive = false;
    };
  }, [symbol, signals.length, interval, params]);

  return (
    <div className="flex min-h-screen w-full">
      <Sidebar />
      <div className="min-w-0 flex-1">
        <TopNav />
        <main className="grid grid-cols-1 gap-4 px-6 pb-8 lg:grid-cols-12">
          {/* LSTM next-hour prediction (BTC/USDT 1h only) */}
          <div className="lg:col-span-12">
            <MLPredictionCard />
          </div>

          {/* Live accuracy: each prediction checked against the next candle */}
          <div className="lg:col-span-12">
            <MLPerformanceCard />
          </div>

          <div className="card-surface card-in lg:col-span-12">
            <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
              <div>
                <h1 className="font-display text-xl font-bold">
                  Signal History
                </h1>
                <p className="mt-1 text-xs text-muted-foreground">
                  Strategy: EMA(12/26) crossover + RSI(14) filter + MACD
                  confirmation · ATR-sized SL/TP · 2:1 R:R
                </p>
              </div>
              <div className="flex items-center gap-2">
                <div className="flex items-center gap-1 rounded-lg border bg-background/40 p-1">
                  {SYMBOLS.map((s) => (
                    <button
                      key={s}
                      onClick={() => setSymbol(s)}
                      className={`rounded-md px-2 py-1 text-xs font-medium transition ${
                        symbol === s
                          ? "bg-gold text-primary-foreground"
                          : "text-muted-foreground hover:text-white"
                      }`}
                    >
                      {s.replace("USDT", "")}
                    </button>
                  ))}
                </div>
                <div className="flex items-center gap-1 rounded-lg border bg-background/40 p-1">
                  {["15m", "1h", "4h", "1d"].map((iv) => (
                    <button
                      key={iv}
                      onClick={() => setInterval(iv)}
                      className={`rounded-md px-2 py-1 text-xs font-medium transition ${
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

            <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-5">
              {SYMBOLS.map((s) => {
                const c = s === symbol ? signals.length : (counts[s] ?? 0);
                const active = s === symbol;
                return (
                  <button
                    key={s}
                    onClick={() => setSymbol(s)}
                    className={`rounded-xl border p-3 text-left transition ${
                      active
                        ? "border-gold/40 bg-gold/5"
                        : "border-white/5 bg-background/40 hover:bg-white/[0.04]"
                    }`}
                  >
                    <div className="text-[10px] uppercase tracking-wider text-muted-foreground">
                      {s.replace("USDT", "/USDT")}
                    </div>
                    <div className="mt-1 font-display text-xl font-bold">
                      {c}
                    </div>
                    <div className="text-[10px] text-muted-foreground">
                      signals · {interval}
                    </div>
                  </button>
                );
              })}
            </div>

            <div className="overflow-x-auto">
              <table className="w-full min-w-[860px] text-left text-sm">
                <thead className="text-[11px] uppercase tracking-wider text-muted-foreground">
                  <tr className="border-b">
                    <th className="py-2 pr-4">Time</th>
                    <th className="py-2 pr-4">Pair</th>
                    <th className="py-2 pr-4">Tf</th>
                    <th className="py-2 pr-4">Dir</th>
                    <th className="py-2 pr-4">Entry</th>
                    <th className="py-2 pr-4">Take Profit</th>
                    <th className="py-2 pr-4">Stop Loss</th>
                    <th className="py-2 pr-4">Confidence</th>
                  </tr>
                </thead>
                <tbody>
                  {loading && (
                    <tr>
                      <td
                        colSpan={8}
                        className="py-8 text-center text-muted-foreground"
                      >
                        Analyzing {symbol.replace("USDT", "/USDT")}…
                      </td>
                    </tr>
                  )}
                  {!loading && signals.length === 0 && (
                    <tr>
                      <td
                        colSpan={8}
                        className="py-8 text-center text-muted-foreground"
                      >
                        No qualifying signals in this window. Try a different
                        symbol or timeframe.
                      </td>
                    </tr>
                  )}
                  {!loading &&
                    signals
                      .slice()
                      .reverse()
                      .map((s, i) => (
                        <tr
                          key={i}
                          className="border-b border-white/5 last:border-0 hover:bg-white/[0.02]"
                        >
                          <td className="py-3 pr-4 font-mono-data text-xs text-muted-foreground">
                            {new Date(s.time * 1000).toLocaleString()}
                          </td>
                          <td className="py-3 pr-4">
                            {s.symbol.replace("USDT", "/USDT")}
                          </td>
                          <td className="py-3 pr-4 font-mono-data text-xs text-muted-foreground">
                            {interval}
                          </td>
                          <td
                            className={`py-3 pr-4 font-semibold ${s.direction === "BUY" ? "text-profit" : "text-loss"}`}
                          >
                            {s.direction}
                          </td>
                          <td className="py-3 pr-4 font-mono-data">
                            {s.entry.toLocaleString(undefined, {
                              maximumFractionDigits: 2,
                            })}
                          </td>
                          <td className="py-3 pr-4 font-mono-data text-profit">
                            {s.target.toLocaleString(undefined, {
                              maximumFractionDigits: 2,
                            })}
                          </td>
                          <td className="py-3 pr-4 font-mono-data text-loss">
                            {s.stop.toLocaleString(undefined, {
                              maximumFractionDigits: 2,
                            })}
                          </td>
                          <td className="py-3 pr-4">
                            <div className="flex items-center gap-2">
                              <div className="h-1.5 w-20 rounded-full bg-white/5">
                                <div
                                  className="h-full rounded-full bg-gold"
                                  style={{ width: `${s.confidence}%` }}
                                />
                              </div>
                              <span className="font-mono-data text-xs text-gold">
                                {s.confidence}%
                              </span>
                            </div>
                          </td>
                        </tr>
                      ))}
                </tbody>
              </table>
            </div>
          </div>
        </main>
      </div>
    </div>
  );
}
