import { createFileRoute } from "@tanstack/react-router";
import { useState } from "react";
import { Sidebar } from "@/components/Sidebar";
import { TopNav } from "@/components/TopNav";
import { CandlestickCard } from "@/components/CandlestickCard";
import {
  WelcomeCard,
  PriceCard,
  SignalCard,
  StrategiesCard,
  OrderBookCard,
  WatchlistCard,
  PerformanceSummaryCard,
  LiveEquityCard,
  TradeOutcomesCard,
} from "@/components/cards";

export const Route = createFileRoute("/")({
  component: Dashboard,
});

function Dashboard() {
  const [symbol, setSymbol] = useState("BTCUSDT");
  return (
    <div className="flex min-h-screen w-full">
      <Sidebar />
      <div className="min-w-0 flex-1">
        <TopNav />
        <main className="grid grid-cols-1 gap-4 px-6 pb-8 md:grid-cols-6 lg:grid-cols-12">
          {/* Hero */}
          <div className="md:col-span-6 lg:col-span-12">
            <WelcomeCard symbol={symbol} />
          </div>

          {/* Live prices */}
          <div className="md:col-span-2 lg:col-span-4">
            <PriceCard symbol="BTCUSDT" />
          </div>
          <div className="md:col-span-2 lg:col-span-4">
            <PriceCard symbol="ETHUSDT" />
          </div>
          <div className="md:col-span-2 lg:col-span-4">
            <PriceCard symbol="SOLUSDT" />
          </div>

          {/* Chart + Signal Engine — SAME SIZE (6/6) */}
          <div className="md:col-span-6 lg:col-span-6">
            <CandlestickCard symbol={symbol} onSymbolChange={setSymbol} />
          </div>
          <div className="md:col-span-6 lg:col-span-6">
            <SignalCard symbol={symbol} />
          </div>

          {/* Performance summary — 4 metrics in ONE card */}
          <div className="lg:col-span-12">
            <PerformanceSummaryCard symbol={symbol} />
          </div>

          {/* Equity curve + live trade outcomes */}
          <div className="lg:col-span-8 md:col-span-6">
            <LiveEquityCard symbol={symbol} />
          </div>
          <div className="lg:col-span-4 md:col-span-6">
            <TradeOutcomesCard symbol={symbol} />
          </div>

          {/* Watchlist + order book + strategies */}
          <div className="lg:col-span-4 md:col-span-6">
            <WatchlistCard onSelect={setSymbol} />
          </div>
          <div className="lg:col-span-4 md:col-span-6">
            <OrderBookCard symbol={symbol} />
          </div>
          <div className="lg:col-span-4 md:col-span-6">
            <StrategiesCard />
          </div>
        </main>
      </div>
    </div>
  );
}
