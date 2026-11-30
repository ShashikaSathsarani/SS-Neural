import { createFileRoute } from "@tanstack/react-router";
import { useMemo, useState } from "react";
import { Sidebar } from "@/components/Sidebar";
import { TopNav } from "@/components/TopNav";
import {
  RadialActivityCard,
  StrategiesCard,
  BacktestMetricsRow,
  LiveEquityCard,
  SignalCard,
  WatchlistCard,
} from "@/components/cards";

export const Route = createFileRoute("/portfolio")({
  component: PortfolioPage,
});

function PortfolioPage() {
  const [symbol, setSymbol] = useState("BTCUSDT");
  return (
    <div className="flex min-h-screen w-full">
      <Sidebar />
      <div className="min-w-0 flex-1">
        <TopNav />
        <main className="grid grid-cols-1 gap-4 px-6 pb-8 lg:grid-cols-12">
          <div className="card-surface card-in lg:col-span-12">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h1 className="font-display text-xl font-bold">Portfolio &amp; Backtest</h1>
                <p className="mt-1 text-xs text-muted-foreground">
                  Paper-trading simulation · 2% risk per trade · exit on TP/SL wick touch (worst-case on ambiguity) ·
                  computed by the Python backend.
                </p>
              </div>
              <div className="flex items-center gap-1 rounded-lg border bg-background/40 p-1">
                {["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT"].map((s) => (
                  <button
                    key={s}
                    onClick={() => setSymbol(s)}
                    className={`rounded-md px-2.5 py-1 text-xs font-medium transition ${
                      symbol === s ? "bg-gold text-primary-foreground" : "text-muted-foreground hover:text-white"
                    }`}
                  >
                    {s.replace("USDT", "")}
                  </button>
                ))}
              </div>
            </div>
          </div>

          <BacktestMetricsRow symbol={symbol} />
          <div className="lg:col-span-8">
            <LiveEquityCard symbol={symbol} />
          </div>
          <div className="lg:col-span-4">
            <RadialActivityCard />
          </div>
          <div className="lg:col-span-4">
            <WatchlistCard onSelect={setSymbol} />
          </div>
          <div className="lg:col-span-5">
            <SignalCard symbol={symbol} />
          </div>
          <div className="lg:col-span-3">
            <StrategiesCard />
          </div>
        </main>
      </div>
    </div>
  );
}
