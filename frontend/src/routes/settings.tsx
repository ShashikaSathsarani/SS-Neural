import { createFileRoute } from "@tanstack/react-router";
import { useEffect, useState, type FormEvent } from "react";
import { Sidebar } from "@/components/Sidebar";
import { TopNav } from "@/components/TopNav";
import {
  useStrategyParams,
  setStrategyParams,
  resetStrategyParams,
  PARAM_LIMITS,
  validateParams,
} from "@/lib/params-store";
import { DEFAULT_PARAMS, type StrategyParams } from "@/lib/types";
import { useAuth } from "@/lib/auth";
import { useBotStatus } from "@/lib/api";
import { usePrefs, setPrefs } from "@/lib/prefs";
import { AlertTriangle, Bot, CheckCircle2, KeyRound, SlidersHorizontal, UserRound } from "lucide-react";

export const Route = createFileRoute("/settings")({
  component: SettingsPage,
});

function SettingsPage() {
  return (
    <div className="flex min-h-screen w-full">
      <Sidebar />
      <div className="min-w-0 flex-1">
        <TopNav />
        <main className="grid max-w-4xl grid-cols-1 gap-4 px-6 pb-8">
          <AccountCard />
          <StrategyCard />
          <BotCard />
        </main>
      </div>
    </div>
  );
}

/* ---------------------------------------------------------------- Account */

const MIN_PASSWORD = 10; // matches backend services/auth.py MIN_PASSWORD_LEN

function AccountCard() {
  const { user, changePassword } = useAuth();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  const problem =
    next && next.length < MIN_PASSWORD
      ? `At least ${MIN_PASSWORD} characters`
      : next && current && next === current
        ? "Must be different from the current password"
        : confirm && next !== confirm
          ? "The two new passwords don’t match"
          : null;
  const ready = !!current && !!next && !!confirm && !problem && !busy;

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!ready) return;
    setBusy(true);
    setMsg(null);
    try {
      await changePassword(current, next);
      setCurrent("");
      setNext("");
      setConfirm("");
      setMsg({ ok: true, text: "Password changed. Other devices signed in to this account have been signed out." });
    } catch (err) {
      setMsg({ ok: false, text: err instanceof Error ? err.message : String(err) });
    } finally {
      setBusy(false);
    }
  }

  const input =
    "rounded-lg border bg-background px-3 py-2 text-sm text-white focus:border-gold/50 focus:outline-none";
  return (
    <section className="card-surface flex flex-col gap-4">
      <div className="flex items-center gap-2">
        <UserRound className="h-4 w-4 text-gold" />
        <h1 className="font-display text-xl font-bold">Account</h1>
      </div>
      {user && (
        <div className="grid gap-2 rounded-lg border border-white/5 bg-background/40 p-3 text-xs sm:grid-cols-3">
          <div>
            <div className="text-muted-foreground">Name</div>
            <div className="text-sm">{user.displayName}</div>
          </div>
          <div>
            <div className="text-muted-foreground">Email</div>
            <div className="text-sm">{user.email}</div>
          </div>
          <div>
            <div className="text-muted-foreground">Last sign-in</div>
            <div className="text-sm">
              {user.lastLoginAt ? new Date(user.lastLoginAt).toLocaleString() : "—"}
            </div>
          </div>
        </div>
      )}

      <form onSubmit={submit} className="flex flex-col gap-3">
        <div className="flex items-center gap-2 text-sm font-semibold">
          <KeyRound className="h-3.5 w-3.5 text-muted-foreground" /> Change password
        </div>
        <div className="grid gap-3 sm:grid-cols-3">
          <label className="flex flex-col gap-1 text-xs text-muted-foreground">
            Current password
            <input type="password" autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} className={input} />
          </label>
          <label className="flex flex-col gap-1 text-xs text-muted-foreground">
            New password
            <input type="password" autoComplete="new-password" value={next} onChange={(e) => setNext(e.target.value)} className={input} />
          </label>
          <label className="flex flex-col gap-1 text-xs text-muted-foreground">
            Repeat new password
            <input type="password" autoComplete="new-password" value={confirm} onChange={(e) => setConfirm(e.target.value)} className={input} />
          </label>
        </div>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className={`text-[11px] ${problem ? "text-loss" : "text-muted-foreground"}`}>
            {problem ?? `At least ${MIN_PASSWORD} characters. Changing it signs this account out everywhere else.`}
          </p>
          <button
            type="submit"
            disabled={!ready}
            className="rounded-lg border border-gold/30 bg-gold/10 px-4 py-2 text-xs font-semibold text-gold transition hover:bg-gold/20 disabled:cursor-not-allowed disabled:opacity-40"
          >
            {busy ? "Changing…" : "Change password"}
          </button>
        </div>
        {msg && (
          <div className={`flex items-start gap-2 rounded-lg p-2.5 text-xs ${msg.ok ? "bg-profit/10 text-profit" : "bg-loss/10 text-loss"}`}>
            {msg.ok ? <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0" /> : <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />}
            {msg.text}
          </div>
        )}
      </form>
    </section>
  );
}

/* ------------------------------------------------------- Strategy settings */

const FIELDS: { key: keyof StrategyParams; label: string; hint: string }[] = [
  { key: "emaFast", label: "EMA Fast", hint: "candles" },
  { key: "emaSlow", label: "EMA Slow", hint: "candles" },
  { key: "rsiPeriod", label: "RSI Period", hint: "candles" },
  { key: "atrPeriod", label: "ATR Period", hint: "candles" },
  { key: "atrStopMult", label: "ATR Stop Multiple", hint: "stop distance, × ATR" },
  { key: "rrRatio", label: "Reward : Risk", hint: "target = stop distance × this" },
  { key: "rsiLower", label: "RSI Floor (shorts)", hint: "shorts need RSI above this" },
  { key: "rsiUpper", label: "RSI Ceiling (longs)", hint: "longs need RSI below this" },
  { key: "minConfidence", label: "Min Confidence", hint: "%, signals below are ignored" },
];

function StrategyCard() {
  const params = useStrategyParams();
  // Typed values are drafts until you leave the box or press Enter.
  const [draft, setDraft] = useState<Record<string, string>>({});
  const [errors, setErrors] = useState<Partial<Record<keyof StrategyParams, string>>>({});
  useEffect(() => {
    setDraft({});
    setErrors({});
  }, [params]);

  const changed = FIELDS.filter((f) => params[f.key] !== DEFAULT_PARAMS[f.key]);

  function commit(key: keyof StrategyParams) {
    if (draft[key] === undefined) return;
    const value = parseFloat(draft[key]);
    const candidate = { ...params, [key]: value };
    const errs = validateParams(candidate);
    if (Object.keys(errs).length > 0) {
      setErrors(errs);
      return; // keep the draft so it can be fixed; nothing is applied
    }
    setErrors({});
    setStrategyParams({ [key]: value });
  }

  return (
    <section className="card-surface flex flex-col gap-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-start gap-2">
          <SlidersHorizontal className="mt-1 h-4 w-4 text-gold" />
          <div>
            <h1 className="font-display text-xl font-bold">Strategy Settings</h1>
            <p className="mt-1 text-xs text-muted-foreground">
              EMA crossover + RSI/MACD confirmation with ATR-sized stops. These change what{" "}
              <b>you</b> see in <b>this browser</b>: chart markers, Signal Engine and the
              Analytics backtest. <b>The paper bot always trades with the defaults.</b>
            </p>
          </div>
        </div>
        <button
          onClick={() => resetStrategyParams()}
          disabled={changed.length === 0}
          className="rounded-lg border border-gold/30 bg-gold/5 px-3 py-2 text-xs font-semibold text-gold transition hover:bg-gold/10 disabled:cursor-not-allowed disabled:opacity-40"
        >
          Reset to defaults
        </button>
      </div>

      {changed.length > 0 && (
        <div className="flex items-start gap-2 rounded-lg bg-gold/10 p-2.5 text-xs text-gold-light">
          <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
          {changed.length} setting{changed.length === 1 ? " differs" : "s differ"} from the defaults, so
          what you see here can differ from what the bot trades.
        </div>
      )}

      <div className="grid gap-3 sm:grid-cols-2 md:grid-cols-3">
        {FIELDS.map((f) => {
          const lim = PARAM_LIMITS[f.key];
          const isChanged = params[f.key] !== DEFAULT_PARAMS[f.key];
          const err = errors[f.key];
          return (
            <label key={f.key} className="flex flex-col gap-1 text-xs text-muted-foreground">
              <span className="flex items-center justify-between gap-2">
                <span className={isChanged ? "text-gold" : undefined}>{f.label}</span>
                <span className="text-[10px]">default {DEFAULT_PARAMS[f.key]}</span>
              </span>
              <input
                type="number"
                value={draft[f.key] ?? String(params[f.key])}
                min={lim.min}
                max={lim.max}
                step={lim.step}
                onChange={(e) => setDraft((d) => ({ ...d, [f.key]: e.target.value }))}
                onBlur={() => commit(f.key)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") commit(f.key);
                  if (e.key === "Escape") {
                    setDraft((d) => {
                      const rest = { ...d };
                      delete rest[f.key];
                      return rest;
                    });
                    setErrors({});
                  }
                }}
                aria-invalid={!!err}
                className={`rounded-lg border bg-background px-3 py-2 text-sm text-white focus:outline-none ${
                  err ? "border-loss/60" : isChanged ? "border-gold/40" : "focus:border-gold/50"
                }`}
              />
              <span className={`text-[10px] ${err ? "text-loss" : ""}`}>
                {err ?? `${f.hint} · ${lim.min}–${lim.max}`}
              </span>
            </label>
          );
        })}
      </div>
      <div className="rounded-lg border border-white/5 bg-background/40 p-3 text-[11px] text-muted-foreground font-mono-data">
        stop = entry ± {params.atrStopMult}×ATR · target = entry ±{" "}
        {(params.rrRatio * params.atrStopMult).toFixed(2)}×ATR · R:R {params.rrRatio}:1 · break-even
        win rate ≈ {(100 / (1 + params.rrRatio)).toFixed(0)}%
      </div>
      <p className="text-[11px] text-muted-foreground">
        A value is applied when you leave the box or press Enter (Esc undoes the typing).
      </p>
    </section>
  );
}

/* ---------------------------------------------------------------- Paper bot */

function ago(sec: number, now: number) {
  const s = Math.max(0, Math.round(now - sec));
  if (s < 90) return `${s}s ago`;
  if (s < 5400) return `${Math.round(s / 60)} min ago`;
  return `${Math.round(s / 3600)} h ago`;
}

function BotCard() {
  const { data: b, error } = useBotStatus();
  const prefs = usePrefs();
  const now = b?.serverTime ?? Date.now() / 1000;
  const health = !b
    ? null
    : !b.running || b.stale
      ? { ok: false, text: b.lastCheckAt ? `Not checking: last check ${ago(b.lastCheckAt, now)}` : "Has not checked the market yet" }
      : b.lastCheckOk === false
        ? { ok: false, text: `Last check ${ago(b.lastCheckAt!, now)} had a problem` }
        : { ok: true, text: `Running · last market check ${ago(b.lastCheckAt!, now)}` };
  const differs =
    b && (Object.keys(b.params) as (keyof StrategyParams)[]).filter((k) => b.params[k] !== DEFAULT_PARAMS[k]);

  return (
    <section className="card-surface flex flex-col gap-4">
      <div className="flex items-center gap-2">
        <Bot className="h-4 w-4 text-gold" />
        <h2 className="font-display text-lg font-bold">Paper bot</h2>
        <span className="rounded-md border border-profit/30 bg-profit/10 px-1.5 py-0.5 text-[10px] font-semibold text-profit">
          PAPER · no real orders
        </span>
      </div>

      {error && !b && <p className="text-xs text-loss">Couldn’t load the bot status: {error}</p>}

      {b && health && (
        <div className={`flex items-start gap-2 rounded-lg p-2.5 text-xs ${health.ok ? "bg-profit/10 text-profit" : "bg-loss/10 text-loss"}`}>
          {health.ok ? <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0" /> : <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />}
          <div>
            {health.text}
            {!health.ok && b.lastError && (
              <div className="mt-0.5 break-words text-[11px] opacity-80">
                {b.lastError}
                {b.lastErrorAt ? ` (${ago(b.lastErrorAt, now)})` : ""}
              </div>
            )}
          </div>
        </div>
      )}

      {b && (
        <div className="grid gap-x-6 gap-y-2 rounded-lg border border-white/5 bg-background/40 p-3 text-xs sm:grid-cols-2">
          <Row k="Coins" v={b.symbols.map((s) => s.replace("USDT", "")).join(", ")} />
          <Row k="Timeframe" v={b.interval} />
          <Row k="Opens a trade" v={`only on a new signal (within ${b.liveWindowCandles} candles of it)`} />
          <Row k="Trades expire after" v={`${b.maxBars} candles`} />
          <Row k="Checks the market" v={`every ${b.pollSeconds} s`} />
          <Row k="Open positions" v={String(b.openTrades)} />
          <Row k="Running since" v={b.startedAt ? new Date(b.startedAt * 1000).toLocaleString() : "—"} />
          <Row
            k="Strategy settings"
            v={`defaults · EMA ${b.params.emaFast}/${b.params.emaSlow} · stop ${b.params.atrStopMult}×ATR · ${b.params.rrRatio}:1 · conf ≥ ${b.params.minConfidence}%`}
          />
        </div>
      )}
      {differs && differs.length > 0 && (
        <p className="text-[11px] text-gold">
          Note: the server’s defaults differ from this app’s built-in defaults for {differs.join(", ")}.
        </p>
      )}

      <div className="flex items-center justify-between gap-4 rounded-xl border bg-background/40 p-4">
        <div className="min-w-0">
          <div className="text-sm font-medium">Trade pop-ups</div>
          <div className="text-xs text-muted-foreground">
            Show a pop-up when the bot opens or closes a trade (this browser only).
          </div>
        </div>
        <button
          role="switch"
          aria-checked={prefs.tradePopups}
          aria-label="Trade pop-ups"
          onClick={() => setPrefs({ tradePopups: !prefs.tradePopups })}
          className={`relative h-6 w-11 shrink-0 rounded-full transition ${prefs.tradePopups ? "bg-gold" : "bg-white/10"}`}
        >
          <span className={`absolute top-0.5 h-5 w-5 rounded-full bg-white transition ${prefs.tradePopups ? "left-[22px]" : "left-0.5"}`} />
        </button>
      </div>
    </section>
  );
}

function Row({ k, v }: { k: string; v: string }) {
  return (
    <div className="flex justify-between gap-3">
      <span className="text-muted-foreground">{k}</span>
      <span className="text-right">{v}</span>
    </div>
  );
}
