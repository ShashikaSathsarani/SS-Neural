import { createFileRoute } from "@tanstack/react-router";
import { Sidebar } from "@/components/Sidebar";
import { TopNav } from "@/components/TopNav";
import { MLPredictionCard } from "@/components/MLPredictionCard";
import { MLPerformanceCard } from "@/components/MLPerformanceCard";
// Signal History is hidden; its code lives in components/SignalHistoryCard.tsx.

export const Route = createFileRoute("/signals")({
  component: SignalsPage,
});

function SignalsPage() {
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
        </main>
      </div>
    </div>
  );
}
