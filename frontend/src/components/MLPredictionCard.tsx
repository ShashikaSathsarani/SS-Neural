import { Brain, ArrowUp, ArrowDown, Minus, AlertTriangle } from "lucide-react";
import { usePrediction } from "@/lib/api";
import type { MLPrediction, MLRegime, MLSignal } from "@/lib/types";

/**
 * Next-hour BTC/USDT direction from the LSTM model
 * (ML_Model/api/api/predictor.py → backend /api/ml/predict).
 *
 * The model only covers BTC/USDT on the 1h timeframe, whatever symbol or
 * interval is selected elsewhere on the page.
 */

const REGIME_LABEL: Record<MLRegime, string> = {
  Bull_LowVol: "Bull · Low vol",
  Bull_HighVol: "Bull · High vol",
  Bear_LowVol: "Bear · Low vol",
  Bear_HighVol: "Bear · High vol",
};

function signalStyle(signal: MLSignal) {
  if (signal === "UP")
    return {
      text: "text-profit",
      bg: "bg-profit/10",
      Icon: ArrowUp,
      label: "UP",
    };
  if (signal === "DOWN")
    return {
      text: "text-loss",
      bg: "bg-loss/10",
      Icon: ArrowDown,
      label: "DOWN",
    };
  return {
    text: "text-muted-foreground",
    bg: "bg-white/5",
    Icon: Minus,
    label: "NO SIGNAL",
  };
}

function fmtTime(iso: string) {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString();
}

export function MLPredictionCard() {
  const { data, loading, error } = usePrediction();

  return (
    <section className="card-surface card-in">
      <div className="mb-4 flex items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <Brain className="h-4 w-4 text-gold" />
          <h2 className="font-display text-base font-bold">ML Prediction</h2>
          <span className="rounded-md border px-1.5 py-0.5 text-[10px] text-muted-foreground">
            LSTM · BTC/USDT · next 1h
          </span>
        </div>
        {data && (
          <span className="font-mono-data text-[10px] text-muted-foreground">
            Model trained {fmtTime(data.model_trained_on)}
          </span>
        )}
      </div>

      {loading && !data && (
        <p className="py-6 text-center text-sm text-muted-foreground">
          Loading prediction…
        </p>
      )}

      {error && !data && (
        <div className="flex items-start gap-2 rounded-xl border border-loss/20 bg-loss/5 p-3 text-xs">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-loss" />
          <div>
            <div className="font-semibold text-loss">
              Prediction unavailable
            </div>
            <div className="mt-1 break-words text-muted-foreground">
              {error}
            </div>
            <div className="mt-1 text-muted-foreground">
              Check that the ML predictor is running on port 8001 and that the
              model has been bootstrapped.
            </div>
          </div>
        </div>
      )}

      {data && <PredictionBody data={data} />}
    </section>
  );
}

function PredictionBody({ data }: { data: MLPrediction }) {
  const s = signalStyle(data.signal);
  const upPct = Math.round(data.prob_up * 1000) / 10;
  const downPct = Math.round(data.prob_down * 1000) / 10;
  return (
    <div className="grid grid-cols-1 gap-4 md:grid-cols-4">
      {/* Signal */}
      <div className={`flex items-center gap-3 rounded-xl p-3 ${s.bg}`}>
        <s.Icon className={`h-8 w-8 ${s.text}`} />
        <div>
          <div className="text-[10px] uppercase tracking-wider text-muted-foreground">
            Signal
          </div>
          <div className={`font-display text-xl font-bold ${s.text}`}>
            {s.label}
          </div>
          {data.signal === "NO_SIGNAL" && (
            <div className="text-[10px] text-muted-foreground">
              Leaning {data.prediction}, below threshold
            </div>
          )}
        </div>
      </div>

      {/* Probability bar */}
      <div className="rounded-xl bg-background/40 p-3 md:col-span-2">
        <div className="mb-2 flex justify-between text-xs">
          <span className="text-profit">P(up) {upPct}%</span>
          <span className="text-loss">P(down) {downPct}%</span>
        </div>
        <div className="flex h-2 overflow-hidden rounded-full bg-white/5">
          <div className="h-full bg-profit" style={{ width: `${upPct}%` }} />
          <div className="h-full bg-loss" style={{ width: `${downPct}%` }} />
        </div>
        <div className="mt-2 text-[11px] text-muted-foreground">
          {data.confidence_label} · threshold{" "}
          {Math.round(data.confidence_threshold * 100)}%
        </div>
      </div>

      {/* Context */}
      <div className="rounded-xl bg-background/40 p-3 text-xs">
        <div className="flex justify-between">
          <span className="text-muted-foreground">Regime</span>
          <span>{REGIME_LABEL[data.regime] ?? data.regime}</span>
        </div>
        <div className="mt-1 flex justify-between">
          <span className="text-muted-foreground">Close</span>
          <span className="font-mono-data">
            {data.close_price.toLocaleString(undefined, {
              maximumFractionDigits: 2,
            })}
          </span>
        </div>
        <div className="mt-1 flex justify-between">
          <span className="text-muted-foreground">Candle</span>
          <span className="font-mono-data">
            {fmtTime(data.signal_candle_time)}
          </span>
        </div>
      </div>

      <p className="text-[10px] text-muted-foreground md:col-span-4">
        {data.disclaimer}
      </p>
    </div>
  );
}
