import { createFileRoute } from "@tanstack/react-router";
import { useState } from "react";
import { Sidebar } from "@/components/Sidebar";
import { TopNav } from "@/components/TopNav";
import { useStrategyParams, setStrategyParams, resetStrategyParams } from "@/lib/params-store";

export const Route = createFileRoute("/settings")({
  component: SettingsPage,
});

function NumberField({ label, value, min, max, step = 1, onChange }: { label: string; value: number; min?: number; max?: number; step?: number; onChange: (v: number) => void }) {
  return (
    <label className="flex flex-col gap-1 text-xs text-muted-foreground">
      {label}
      <input
        type="number"
        value={value}
        min={min}
        max={max}
        step={step}
        onChange={(e) => {
          const v = parseFloat(e.target.value);
          if (!Number.isNaN(v)) onChange(v);
        }}
        className="rounded-lg border bg-background px-3 py-2 text-sm text-white focus:border-gold/50 focus:outline-none"
      />
    </label>
  );
}

function SettingsPage() {
  const params = useStrategyParams();
  const [, force] = useState(0);
  const update = (patch: Partial<typeof params>) => setStrategyParams(patch);

  return (
    <div className="flex min-h-screen w-full">
      <Sidebar />
      <div className="min-w-0 flex-1">
        <TopNav />
        <main className="grid max-w-3xl grid-cols-1 gap-4 px-6 pb-8">
          <div className="card-surface flex flex-col gap-4">
            <div className="flex items-center justify-between">
              <div>
                <h1 className="font-display text-xl font-bold">Strategy Parameters</h1>
                <p className="mt-1 text-xs text-muted-foreground">
                  EMA crossover + RSI/MACD confirmation with ATR-sized risk. Changes are sent to the backend on every
                  request, so the dashboard re-evaluates immediately.
                </p>
              </div>
              <button
                onClick={() => {
                  resetStrategyParams();
                  force((n) => n + 1);
                }}
                className="rounded-lg border border-gold/30 bg-gold/5 px-3 py-2 text-xs font-semibold text-gold transition hover:bg-gold/10"
              >
                Reset to defaults
              </button>
            </div>
            <div className="grid gap-3 sm:grid-cols-2 md:grid-cols-3">
              <NumberField label="EMA Fast" value={params.emaFast} min={2} max={50} onChange={(v) => update({ emaFast: Math.round(v) })} />
              <NumberField label="EMA Slow" value={params.emaSlow} min={5} max={200} onChange={(v) => update({ emaSlow: Math.round(v) })} />
              <NumberField label="RSI Period" value={params.rsiPeriod} min={2} max={50} onChange={(v) => update({ rsiPeriod: Math.round(v) })} />
              <NumberField label="ATR Period" value={params.atrPeriod} min={5} max={50} onChange={(v) => update({ atrPeriod: Math.round(v) })} />
              <NumberField label="ATR Stop Multiple" value={params.atrStopMult} min={0.5} max={5} step={0.1} onChange={(v) => update({ atrStopMult: v })} />
              <NumberField label="Reward : Risk" value={params.rrRatio} min={1} max={6} step={0.25} onChange={(v) => update({ rrRatio: v })} />
              <NumberField label="RSI Oversold Floor" value={params.rsiLower} min={5} max={45} onChange={(v) => update({ rsiLower: v })} />
              <NumberField label="RSI Overbought Ceiling" value={params.rsiUpper} min={55} max={95} onChange={(v) => update({ rsiUpper: v })} />
              <NumberField label="Min Confidence" value={params.minConfidence} min={0} max={100} onChange={(v) => update({ minConfidence: v })} />
            </div>
            <div className="rounded-lg border border-white/5 bg-background/40 p-3 text-[11px] text-muted-foreground font-mono-data">
              stop = entry ± {params.atrStopMult}×ATR · target = entry ± {(params.rrRatio * params.atrStopMult).toFixed(2)}×ATR · R:R {params.rrRatio}:1
            </div>
          </div>

          <div className="card-surface flex flex-col gap-4">
            <h1 className="font-display text-xl font-bold">Binance API Keys</h1>
            <div className="grid gap-3 sm:grid-cols-2">
              <label className="flex flex-col gap-1 text-xs text-muted-foreground">
                Binance API Key
                <input type="password" placeholder="••••••••••••" className="rounded-lg border bg-background px-3 py-2 text-sm text-white focus:border-gold/50 focus:outline-none" />
              </label>
              <label className="flex flex-col gap-1 text-xs text-muted-foreground">
                Binance API Secret
                <input type="password" placeholder="••••••••••••" className="rounded-lg border bg-background px-3 py-2 text-sm text-white focus:border-gold/50 focus:outline-none" />
              </label>
            </div>
            <p className="text-[11px] text-muted-foreground">
              Keys are optional — public market data and the strategy engine work without them. Live order placement
              (signed Binance endpoints) is not yet connected; the bot runs in paper/prediction mode.
            </p>
          </div>

          <div className="card-surface flex flex-col gap-3">
            <h2 className="font-display text-lg font-bold">Bot Behavior</h2>
            <Toggle label="Auto-execute signals" desc="Place trades automatically when confidence ≥ 80% (coming soon)" />
            <Toggle label="Notifications" desc="Push alerts for new BUY/SELL signals" defaultOn />
            <Toggle label="Paper trading" desc="Simulate trades without real orders" defaultOn />
          </div>
        </main>
      </div>
    </div>
  );
}

function Toggle({ label, desc, defaultOn = false }: { label: string; desc: string; defaultOn?: boolean }) {
  const [on, setOn] = useState(defaultOn);
  return (
    <div className="flex items-center justify-between gap-4 rounded-xl border bg-background/40 p-4">
      <div className="min-w-0">
        <div className="text-sm font-medium">{label}</div>
        <div className="text-xs text-muted-foreground">{desc}</div>
      </div>
      <button onClick={() => setOn(!on)} className={`relative h-6 w-11 shrink-0 rounded-full transition ${on ? "bg-gold" : "bg-white/10"}`}>
        <span className={`absolute top-0.5 h-5 w-5 rounded-full bg-white transition ${on ? "left-[22px]" : "left-0.5"}`} />
      </button>
    </div>
  );
}
