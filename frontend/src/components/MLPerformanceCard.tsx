import { useState } from "react";
import { Target, Check, X, Clock, Info } from "lucide-react";
import { useMLHistory, useMLPerformance } from "@/lib/api";
import type { MLWindow, MLWindowStats } from "@/lib/types";

/**
 * Live evaluation of the LSTM: every hourly prediction is logged by the
 * backend and compared with the next candle once it closes.
 */

const WINDOWS: { key: MLWindow; label: string; period: string; maxN: number }[] = [
  { key: "24h", label: "24h", period: "24-hour", maxN: 24 },
  { key: "7d", label: "7 days", period: "7-day", maxN: 7 * 24 },
  { key: "30d", label: "30 days", period: "30-day", maxN: 30 * 24 },
  { key: "all_time", label: "All time", period: "all-time", maxN: Infinity },
];

// Below this many resolved predictions the accuracy is mostly noise.
const MIN_RELIABLE_N = 500;

const pct = (v: number | null | undefined, digits = 1) =>
  v == null ? "—" : `${(v * 100).toFixed(digits)}%`;

/** Standard error of a proportion p measured on n predictions. */
const stdErr = (p: number | null | undefined, n: number) =>
  p == null || n <= 0 ? null : Math.sqrt((p * (1 - p)) / n);

/**
 * Green/red only when the gap to the baseline is larger than ~2 standard
 * errors (about 95% confidence); otherwise the difference could be luck.
 */
function vsBaseline(acc: number | null, se: number | null, base: number | null) {
  if (acc == null || se == null || base == null) return null;
  if (acc - base > 2 * se) return "above" as const;
  if (base - acc > 2 * se) return "below" as const;
  return "unclear" as const;
}

/** Local time range of the PREDICTED candle: [open + 1h, open + 2h]. */
function predictedCandle(basedOnOpenSec: number) {
  const from = new Date((basedOnOpenSec + 3600) * 1000);
  const to = new Date((basedOnOpenSec + 7200) * 1000);
  const hm = (d: Date) =>
    d.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
  const day = from.toLocaleDateString(undefined, { month: "short", day: "numeric" });
  return `${day}, ${hm(from)}–${hm(to)}`;
}

function Stat({
  label,
  value,
  sub,
  tone,
}: {
  label: string;
  value: string;
  sub?: string;
  tone?: "good" | "bad";
}) {
  const color =
    tone === "good" ? "text-profit" : tone === "bad" ? "text-loss" : "";
  return (
    <div className="rounded-xl bg-background/40 p-3">
      <div className="text-[10px] uppercase tracking-wider text-muted-foreground">
        {label}
      </div>
      <div className={`font-display text-lg font-bold ${color}`}>{value}</div>
      {sub && <div className="text-[10px] text-muted-foreground">{sub}</div>}
    </div>
  );
}

function StatsGrid({ s }: { s: MLWindowStats }) {
  if (s.n === 0) {
    return (
      <p className="py-4 text-center text-sm text-muted-foreground">
        No resolved predictions in this period yet. Each prediction is checked
        once the following hourly candle closes.
      </p>
    );
  }
  const verdict = vsBaseline(s.accuracy, s.accuracy_std_error, s.baseline_majority);
  const sigSe = stdErr(s.signals.accuracy, s.signals.n);
  return (
    <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
      <Stat
        label="Accuracy"
        value={pct(s.accuracy)}
        sub={`n=${s.n} · ±${pct(s.accuracy_std_error)}${
          verdict === "above"
            ? " · clearly above baseline"
            : verdict === "below"
              ? " · clearly below baseline"
              : verdict === "unclear"
                ? " · not clearly different from baseline"
                : ""
        }`}
        tone={verdict === "above" ? "good" : verdict === "below" ? "bad" : undefined}
      />
      <Stat
        label="Balanced accuracy"
        value={pct(s.balanced_accuracy)}
        sub="same measure as research (~54%)"
      />
      <Stat
        label="Baseline to beat"
        value={pct(s.baseline_majority)}
        sub={`always guessing the common side · UP ${pct(s.actual_up_rate, 0)} of hours`}
      />
      <Stat
        label="Signals only"
        value={pct(s.signals.accuracy)}
        sub={`n=${s.signals.n}${sigSe == null ? "" : ` · ±${pct(sigSe)}`} · ${pct(s.signals.coverage, 0)} of hours`}
      />
      <Stat
        label="Brier score"
        value={s.brier_score == null ? "—" : s.brier_score.toFixed(4)}
        sub="0.25 = coin flip · lower is better"
      />
    </div>
  );
}

function Breakdown({ s }: { s: MLWindowStats }) {
  if (s.n === 0) return null;
  return (
    <div className="mt-4 grid grid-cols-1 gap-4 md:grid-cols-2">
      <div>
        <div className="mb-2 text-xs font-semibold">By market regime</div>
        <table className="w-full text-xs">
          <tbody>
            {s.by_regime.map((r) => (
              <tr key={r.regime} className="border-t border-border">
                <td className="py-1 text-muted-foreground">
                  {r.regime.replace("_", " · ")}
                </td>
                <td className="py-1 text-right font-mono-data">
                  {pct(r.accuracy)}
                </td>
                <td className="py-1 text-right text-muted-foreground">
                  n={r.n}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div>
        <div className="mb-2 text-xs font-semibold">
          Calibration — when the model says X% up, how often was it up?
        </div>
        <table className="w-full text-xs">
          <thead className="text-muted-foreground">
            <tr>
              <th className="text-left font-normal">Model P(up)</th>
              <th className="text-right font-normal">Actually up</th>
              <th className="text-right font-normal">n</th>
            </tr>
          </thead>
          <tbody>
            {s.calibration.map((c) => (
              <tr key={c.bucket} className="border-t border-border">
                <td className="py-1 font-mono-data">{pct(c.mean_prob_up)}</td>
                <td className="py-1 text-right font-mono-data">
                  {pct(c.actual_up_rate)}
                </td>
                <td className="py-1 text-right text-muted-foreground">{c.n}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function History() {
  const { data, error } = useMLHistory(24);
  if (error && !data)
    return <p className="text-xs text-loss">History unavailable: {error}</p>;
  if (!data) return null;
  if (data.length === 0)
    return (
      <p className="text-xs text-muted-foreground">
        No predictions logged yet. The backend logs one per hour while the ML
        predictor is running.
      </p>
    );
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-xs">
        <thead className="text-muted-foreground">
          <tr className="text-left">
            <th
              className="py-1 font-normal"
              title="The hourly candle the prediction was about (your local time)"
            >
              Predicted candle
            </th>
            <th className="py-1 font-normal">P(up)</th>
            <th className="py-1 font-normal">Predicted</th>
            <th className="py-1 font-normal">Signal</th>
            <th className="py-1 font-normal">Actual</th>
            <th className="py-1 font-normal">Result</th>
          </tr>
        </thead>
        <tbody>
          {data.map((h) => (
            <tr key={h.candle_time} className="border-t border-border">
              <td className="py-1 font-mono-data">
                {predictedCandle(h.candle_time)}
              </td>
              <td className="py-1 font-mono-data">{pct(h.prob_up)}</td>
              <td
                className={
                  h.prediction === "UP" ? "py-1 text-profit" : "py-1 text-loss"
                }
              >
                {h.prediction}
              </td>
              <td className="py-1 text-muted-foreground">
                {h.signal === "NO_SIGNAL" ? "—" : h.signal}
              </td>
              <td className="py-1">
                {h.actual ?? (h.status === "EXPIRED" ? "n/a" : "…")}
              </td>
              <td className="py-1">
                {h.status === "PENDING" ? (
                  <span className="inline-flex items-center gap-1 text-muted-foreground">
                    <Clock className="h-3 w-3" /> pending
                  </span>
                ) : h.status === "EXPIRED" ? (
                  <span className="text-muted-foreground">expired</span>
                ) : h.correct ? (
                  <Check className="h-4 w-4 text-profit" />
                ) : (
                  <X className="h-4 w-4 text-loss" />
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function MLPerformanceCard() {
  const [win, setWin] = useState<MLWindow>("all_time");
  const { data, error } = useMLPerformance();
  const s = data?.windows[win];
  const winMeta = WINDOWS.find((w) => w.key === win)!;

  return (
    <section className="card-surface card-in">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <Target className="h-4 w-4 text-gold" />
          <h2 className="font-display text-base font-bold">
            ML Live Performance
          </h2>
          <span className="rounded-md border px-1.5 py-0.5 text-[10px] text-muted-foreground">
            predictions vs what actually happened
          </span>
        </div>
        <div className="flex gap-1">
          {WINDOWS.map((w) => (
            <button
              key={w.key}
              onClick={() => setWin(w.key)}
              className={`rounded-lg px-2.5 py-1 text-xs ${
                win === w.key
                  ? "bg-gold text-primary-foreground"
                  : "bg-background/40 text-muted-foreground hover:text-foreground"
              }`}
            >
              {w.label}
            </button>
          ))}
        </div>
      </div>

      {error && !data && (
        <p className="text-xs text-loss">Performance unavailable: {error}</p>
      )}

      {s && (
        <>
          {s.n > 0 && s.n < MIN_RELIABLE_N && (
            <div className="mb-3 flex items-start gap-2 rounded-xl bg-gold/10 p-2 text-[11px] text-gold-light">
              <Info className="mt-0.5 h-3.5 w-3.5 shrink-0" />
              {winMeta.maxN < MIN_RELIABLE_N ? (
                <span>
                  A {winMeta.period} period holds at most {winMeta.maxN}{" "}
                  predictions, too few to judge accuracy: results this small
                  swing by several points. Use it to see recent behaviour; use{" "}
                  <b>30 days</b> or <b>All time</b> to judge the model.
                </span>
              ) : (
                <span>
                  Only {s.n} predictions so far: results this small swing by
                  several points. About {MIN_RELIABLE_N} (≈3 weeks of hourly
                  predictions) are needed before comparing with the research
                  figure.
                </span>
              )}
            </div>
          )}
          <StatsGrid s={s} />
          <Breakdown s={s} />
        </>
      )}

      <div className="mt-5">
        <div className="mb-2 text-xs font-semibold">Last 24 predictions</div>
        <History />
      </div>

      {data && (
        <p className="mt-4 text-[10px] text-muted-foreground">
          {data.definition} Log: detailed rows kept{" "}
          {data.retention.detailed_days} days, then folded into daily summaries
          kept {data.retention.summary_days} days
          {data.log.logging_since &&
            ` · logging since ${new Date(data.log.logging_since).toLocaleDateString()}`}
          {data.log.last_trim &&
            ` · last trim ${new Date(data.log.last_trim.at).toLocaleString()}`}
          .
        </p>
      )}
    </section>
  );
}
