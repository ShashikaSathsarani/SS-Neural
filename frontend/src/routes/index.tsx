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
  PerformanceSummaryCard,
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

          {/* Chart — FULL WIDTH */}
          <div className="md:col-span-6 lg:col-span-12">
            <CandlestickCard symbol={symbol} onSymbolChange={setSymbol} />
          </div>

          {/* Performance summary */}
          <div className="lg:col-span-12">
            <PerformanceSummaryCard symbol={symbol} />
          </div>

          {/* Signal Engine + Trade Outcomes + Order Book + Strategies — SAME SIZE (3/3/3/3) */}
          <div className="md:col-span-3 lg:col-span-3">
            <SignalCard symbol={symbol} />
          </div>
          <div className="md:col-span-3 lg:col-span-3">
            <TradeOutcomesCard symbol={symbol} />
          </div>
          <div className="md:col-span-3 lg:col-span-3">
            <OrderBookCard symbol={symbol} />
          </div>
          <div className="md:col-span-3 lg:col-span-3">
            <StrategiesCard />
          </div>
        </main>
      </div>
    </div>
  );
}
