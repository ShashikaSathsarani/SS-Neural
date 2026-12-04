import { Brain, ArrowUp, ArrowDown, Minus, AlertTriangle } from "lucide-react";
import { useEffect, useState } from "react";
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

const HOUR_MS = 3_600_000;
/** After the predicted candle closes, allow this long for the next prediction. */
const STALE_GRACE_MS = 3 * 60_000;

/** "16:00", or "Nov 28, 16:00" when not today (local time). */
function fmtClock(ms: number) {
  const d = new Date(ms);
  const time = d.toLocaleTimeString(undefined, {
    hour: "2-digit",
    minute: "2-digit",
  });
  if (d.toDateString() === new Date().toDateString()) return time;
  return `${d.toLocaleDateString(undefined, { month: "short", day: "numeric" })}, ${time}`;
}

function fmtWait(ms: number) {
  const min = Math.max(1, Math.ceil(ms / 60_000));
  return min >= 60 ? `${Math.floor(min / 60)}h ${min % 60}m` : `${min} min`;
}

/** Short confidence label from the stronger side's probability. */
function confidenceText(prob: number, threshold: number) {
  if (prob >= 0.7) return "Very high (rare, treat with care)";
  if (prob >= 0.6) return "High";
  if (prob >= threshold) return "Moderate";
  return "Low: no signal";
}

/** Re-render every 30 s so countdowns and the out-of-date check stay current. */
function useNow(stepMs = 30_000) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), stepMs);
    return () => clearInterval(t);
  }, [stepMs]);
  return now;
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

      {data && <PredictionBody data={data} error={error} />}
    </section>
  );
}

function PredictionBody({
  data,
  error,
}: {
  data: MLPrediction;
  error: string | null;
}) {
  const now = useNow();
  const s = signalStyle(data.signal);
  const upPct = Math.round(data.prob_up * 1000) / 10;
  const downPct = Math.round(data.prob_down * 1000) / 10;
  const thresholdPct = Math.round(data.confidence_threshold * 100);
  const decisive = Math.max(data.prob_up, data.prob_down);

  // signal_candle_time is the OPEN time of the closed candle the model used.
  // The prediction is about the NEXT candle: [open + 1h, open + 2h].
  const basedOn = new Date(data.signal_candle_time).getTime();
  const valid = Number.isFinite(basedOn);
  const predFrom = basedOn + HOUR_MS;
  const predTo = basedOn + 2 * HOUR_MS;
  const outOfDate = valid && now > predTo + STALE_GRACE_MS;

  return (
    <div className="grid grid-cols-1 gap-4 md:grid-cols-4">
      {outOfDate ? (
        <div className="flex items-start gap-2 rounded-xl border border-gold/30 bg-gold/5 p-3 text-xs md:col-span-4">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-gold" />
          <div>
            <div className="font-semibold text-gold">
              Out of date: the predictor is not answering
            </div>
            <div className="mt-1 text-muted-foreground">
              This is the last prediction received, for the {fmtClock(predFrom)}{" "}
              to {fmtClock(predTo)} candle, which has already closed. A new one
              should have arrived by {fmtClock(predTo + STALE_GRACE_MS)}.
              {error && <span className="break-words"> Last error: {error}</span>}
            </div>
          </div>
        </div>
      ) : (
        error && (
          <div className="text-[11px] text-gold md:col-span-4">
            Last refresh failed; retrying every minute. Showing the latest
            prediction received.
          </div>
        )
      )}

      <div
        className={`grid grid-cols-1 gap-4 md:col-span-4 md:grid-cols-4 ${outOfDate ? "opacity-50" : ""}`}
      >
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
          <div className="relative flex h-2 overflow-hidden rounded-full bg-white/5">
            <div className="h-full bg-profit" style={{ width: `${upPct}%` }} />
            <div className="h-full bg-loss" style={{ width: `${downPct}%` }} />
          </div>
          <div className="mt-2 flex flex-wrap items-center gap-x-1.5 text-[11px] text-muted-foreground">
            <span>Confidence: {confidenceText(decisive, data.confidence_threshold)}</span>
            <span>·</span>
            <span
              className="underline decoration-dotted underline-offset-2"
              title="A signal needs either side to reach this probability. 55% was chosen for the earlier research models (logistic regression / XGBoost); it has not yet been tested for this LSTM, so treat it as provisional."
            >
              signal at ≥{thresholdPct}% (provisional)
            </span>
          </div>
        </div>

        {/* What is being predicted */}
        <div className="rounded-xl bg-background/40 p-3 text-xs">
          <div className="flex justify-between gap-2">
            <span className="text-muted-foreground">Predicting</span>
            <span className="text-right font-mono-data">
              {valid
                ? `${fmtClock(predFrom)}–${fmtClock(predTo).split(", ").pop()} candle`
                : data.signal_candle_time}
            </span>
          </div>
          <div className="mt-1 flex justify-between gap-2">
            <span className="text-muted-foreground">Vs close</span>
            <span className="font-mono-data">
              {data.close_price.toLocaleString(undefined, {
                maximumFractionDigits: 2,
              })}
            </span>
          </div>
          <div className="mt-1 flex justify-between gap-2">
            <span className="text-muted-foreground">Result</span>
            <span className="font-mono-data">
              {!valid
                ? "—"
                : now < predTo
                  ? `in ${fmtWait(predTo - now)}`
                  : outOfDate
                    ? "see Live Performance"
                    : "checking…"}
            </span>
          </div>
          <div className="mt-1 flex justify-between gap-2">
            <span className="text-muted-foreground">Regime</span>
            <span>{REGIME_LABEL[data.regime] ?? data.regime}</span>
          </div>
        </div>
      </div>

      <p className="text-[10px] text-muted-foreground md:col-span-4">
        {data.disclaimer}
      </p>
    </div>
  );
}
