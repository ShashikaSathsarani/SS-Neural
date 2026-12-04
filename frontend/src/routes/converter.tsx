import { createFileRoute } from "@tanstack/react-router";
import { useMemo, useState } from "react";
import { Sidebar } from "@/components/Sidebar";
import { TopNav } from "@/components/TopNav";
import { useConverterRates } from "@/lib/api";
import {
  ArrowLeftRight,
  ArrowDownUp,
  RefreshCw,
  Coins,
  AlertTriangle,
} from "lucide-react";
import type { RateSourceStatus } from "@/lib/api";

export const Route = createFileRoute("/converter")({
  component: ConverterPage,
});

// Default pairs surfaced as quick chips — matches the currencies the user
// asked about (LKR, IDR, QAR fixing the QUR typo, BTC, USDT) plus the
// obvious USD anchor.
const QUICK_PAIRS: { from: string; to: string; amount: number }[] = [
  { from: "BTC", to: "LKR", amount: 1 },
  { from: "ETH", to: "LKR", amount: 1 },
  { from: "USDT", to: "LKR", amount: 100 },
  { from: "BTC", to: "IDR", amount: 0.1 },
  { from: "USD", to: "LKR", amount: 100 },
  { from: "USD", to: "IDR", amount: 100 },
  { from: "USD", to: "QAR", amount: 100 },
  { from: "BTC", to: "USD", amount: 1 },
];

const CRYPTO_BADGE: Record<string, string> = {
  BTC: "#F7931A",
  ETH: "#627EEA",
  BNB: "#F3BA2F",
  SOL: "#14F195",
  XRP: "#23292F",
  USDT: "#26A17B",
  USDC: "#2775CA",
  ADA: "#0033AD",
  DOGE: "#C2A633",
};

function ConverterPage() {
  const { data, loading, error } = useConverterRates(60_000);

  // Defaults match the first quick pair so the page is useful on load.
  const [from, setFrom] = useState("BTC");
  const [to, setTo] = useState("LKR");
  const [amount, setAmount] = useState("1");

  // Build single sorted option list grouped by type.
  const allRates = useMemo(() => {
    if (!data) return null;
    return { ...data.fiats, ...data.cryptos } as Record<string, number>;
  }, [data]);

  const amt = parseFloat(amount);
  const negative = !Number.isNaN(amt) && amt < 0;
  const result = useMemo(() => {
    if (!allRates || !allRates[from] || !allRates[to]) return null;
    if (Number.isNaN(amt) || amt < 0) return null;
    return (amt * allRates[from]) / allRates[to];
  }, [allRates, from, to, amt]);

  const rateText = useMemo(() => {
    if (!allRates || !allRates[from] || !allRates[to]) return null;
    const one = allRates[from] / allRates[to];
    return one;
  }, [allRates, from, to]);

  function swap() {
    setFrom(to);
    setTo(from);
    // Plain number (no thousands separators) so the input can parse it.
    if (result !== null) setAmount(String(Number(result.toPrecision(10))));
  }

  function applyQuick(p: { from: string; to: string; amount: number }) {
    setFrom(p.from);
    setTo(p.to);
    setAmount(String(p.amount));
  }

  const fiats = data ? Object.keys(data.fiats).sort() : [];
  const cryptos = data ? Object.keys(data.cryptos).sort() : [];

  return (
    <div className="flex min-h-screen w-full">
      <Sidebar />
      <div className="min-w-0 flex-1">
        <TopNav />
        <main className="grid grid-cols-1 gap-4 px-6 pb-8 lg:grid-cols-12">
          {/* Header */}
          <div className="card-surface card-in lg:col-span-12">
            <div className="flex items-center justify-between gap-4">
              <div className="flex items-center gap-3">
                <div className="grid h-10 w-10 place-items-center rounded-xl bg-gold/10">
                  <Coins className="h-5 w-5 text-gold" />
                </div>
                <div>
                  <h1 className="font-display text-xl font-bold">
                    Currency Converter
                  </h1>
                  <p className="mt-1 text-xs text-muted-foreground">
                    Crypto prices: Binance (live) · Currency rates:{" "}
                    {data?.attribution ? (
                      <a
                        href={data.attribution.url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="underline decoration-dotted underline-offset-2 hover:text-gold"
                      >
                        {data.attribution.text}
                      </a>
                    ) : (
                      "ExchangeRate-API"
                    )}{" "}
                    (updated once a day)
                  </p>
                </div>
              </div>
              <div className="flex flex-col items-end gap-0.5 text-[11px] text-muted-foreground font-mono-data">
                {data ? (
                  <>
                    <SourceAge label="Crypto" s={data.crypto} timeOnly />
                    <SourceAge label="Currencies" s={data.fiat} />
                  </>
                ) : (
                  <span className="flex items-center gap-2">
                    <RefreshCw
                      className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`}
                    />
                    Loading…
                  </span>
                )}
              </div>
            </div>
          </div>

          {error && (
            <div className="card-surface card-in lg:col-span-12 text-sm text-loss">
              {data
                ? `Couldn’t refresh rates (${error}). Showing the last rates received.`
                : `Couldn’t load rates: ${error}`}
            </div>
          )}

          {data && <SourceWarnings data={data} />}

          {/* The converter */}
          {allRates && (
            <div className="card-surface card-in lg:col-span-12">
              <div className="grid grid-cols-1 gap-4 lg:grid-cols-[1fr_auto_1fr] lg:items-end">
                {/* From */}
                <div className="flex flex-col gap-2">
                  <label className="text-[11px] uppercase tracking-wider text-muted-foreground">
                    From
                  </label>
                  <div className="grid grid-cols-[1fr_auto] gap-2">
                    <select
                      value={from}
                      onChange={(e) => setFrom(e.target.value)}
                      className="rounded-lg border bg-background px-3 py-2 text-sm text-white focus:border-gold/50 focus:outline-none"
                    >
                      {!allRates[from] && (
                        <option value={from} disabled>
                          {from} (unavailable)
                        </option>
                      )}
                      <optgroup label="Crypto">
                        {cryptos.map((c) => (
                          <option key={c} value={c}>
                            {c}
                          </option>
                        ))}
                      </optgroup>
                      <optgroup label="Fiat">
                        {fiats.map((c) => (
                          <option key={c} value={c}>
                            {c}
                          </option>
                        ))}
                      </optgroup>
                    </select>
                    <input
                      type="number"
                      value={amount}
                      onChange={(e) => setAmount(e.target.value)}
                      min="0"
                      step="any"
                      aria-invalid={negative}
                      className={`w-40 rounded-lg border bg-background px-3 py-2 text-right text-sm text-white font-mono-data focus:outline-none ${negative ? "border-loss/60" : "focus:border-gold/50"}`}
                    />
                  </div>
                  {negative && (
                    <span className="text-right text-[11px] text-loss">
                      Enter an amount of 0 or more
                    </span>
                  )}
                </div>

                {/* Swap */}
                <div className="flex justify-center">
                  <button
                    onClick={swap}
                    aria-label="Swap currencies"
                    className="grid h-10 w-10 place-items-center rounded-full border border-white/10 bg-background/60 text-gold transition hover:bg-gold/10"
                  >
                    <ArrowDownUp className="h-4 w-4" />
                  </button>
                </div>

                {/* To */}
                <div className="flex flex-col gap-2">
                  <label className="text-[11px] uppercase tracking-wider text-muted-foreground">
                    To
                  </label>
                  <div className="grid grid-cols-[1fr_auto] gap-2">
                    <select
                      value={to}
                      onChange={(e) => setTo(e.target.value)}
                      className="rounded-lg border bg-background px-3 py-2 text-sm text-white focus:border-gold/50 focus:outline-none"
                    >
                      {!allRates[to] && (
                        <option value={to} disabled>
                          {to} (unavailable)
                        </option>
                      )}
                      <optgroup label="Crypto">
                        {cryptos.map((c) => (
                          <option key={c} value={c}>
                            {c}
                          </option>
                        ))}
                      </optgroup>
                      <optgroup label="Fiat">
                        {fiats.map((c) => (
                          <option key={c} value={c}>
                            {c}
                          </option>
                        ))}
                      </optgroup>
                    </select>
                    <div className="w-40 rounded-lg border border-white/10 bg-white/[0.03] px-3 py-2 text-right text-sm font-mono-data font-semibold text-gold-light">
                      {result === null ? "—" : formatNum(result, 4)}
                    </div>
                  </div>
                </div>
              </div>

              {/* Live rate display */}
              <div className="mt-6 flex flex-wrap items-center gap-x-3 gap-y-1 rounded-xl border border-white/5 bg-background/40 px-4 py-3">
                <span className="flex items-center gap-1.5 text-xs text-muted-foreground">
                  <ArrowLeftRight className="h-3.5 w-3.5" /> Rate
                </span>
                <span className="font-mono-data text-sm text-white">
                  1 {from} = {rateText === null ? "—" : formatNum(rateText, 6)}{" "}
                  {to}
                </span>
                <span className="text-[11px] text-muted-foreground">
                  (1 {from} ={" "}
                  {allRates[from] ? formatNum(allRates[from], 4) : "—"} USD · 1{" "}
                  {to} = {allRates[to] ? formatNum(allRates[to], 6) : "—"} USD)
                </span>
              </div>
            </div>
          )}

          {/* Quick conversions */}
          {allRates && (
            <div className="card-surface card-in lg:col-span-12">
              <h3 className="text-sm font-semibold mb-3">Quick conversions</h3>
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
                {QUICK_PAIRS.map((p, i) => {
                  const r =
                    allRates[p.from] && allRates[p.to]
                      ? (p.amount * allRates[p.from]) / allRates[p.to]
                      : null;
                  const fromColor = CRYPTO_BADGE[p.from];
                  return (
                    <button
                      key={i}
                      onClick={() => applyQuick(p)}
                      className="flex flex-col gap-1 rounded-xl border border-white/5 bg-background/40 p-3 text-left transition hover:border-gold/30"
                    >
                      <div className="flex items-center gap-1.5 text-[11px] text-muted-foreground">
                        {fromColor && (
                          <span
                            className="h-2 w-2 rounded-full"
                            style={{ background: fromColor }}
                          />
                        )}
                        <span>
                          {p.amount} {p.from} → {p.to}
                        </span>
                      </div>
                      <div className="font-mono-data text-sm font-semibold text-gold-light">
                        {r === null ? "—" : formatNum(r, 2)}
                      </div>
                    </button>
                  );
                })}
              </div>
            </div>
          )}

          {/* Reference table */}
          {allRates && (
            <div className="card-surface card-in lg:col-span-12">
              <h3 className="text-sm font-semibold mb-3">
                Reference — value of 1 unit in major currencies
              </h3>
              <div className="overflow-x-auto">
                <table className="w-full min-w-[640px] text-left text-sm">
                  <thead className="text-[11px] uppercase tracking-wider text-muted-foreground">
                    <tr className="border-b">
                      <th className="py-2 pr-4">Unit</th>
                      <th className="py-2 pr-4 text-right">USD</th>
                      <th className="py-2 pr-4 text-right">LKR</th>
                      <th className="py-2 pr-4 text-right">IDR</th>
                      <th className="py-2 pr-4 text-right">QAR</th>
                      <th className="py-2 pr-4 text-right">EUR</th>
                      <th className="py-2 pr-4 text-right">GBP</th>
                    </tr>
                  </thead>
                  <tbody>
                    {["BTC", "ETH", "BNB", "SOL", "XRP", "USDT", "USD"].map(
                      (base) => {
                        const baseRate = allRates[base] ?? null;
                        if (baseRate === null) return null;
                        const cols = [
                          "USD",
                          "LKR",
                          "IDR",
                          "QAR",
                          "EUR",
                          "GBP",
                        ].map((c) => {
                          const r = allRates[c] ? baseRate / allRates[c] : null;
                          return r === null
                            ? "—"
                            : formatNum(r, r > 1000 ? 2 : 4);
                        });
                        return (
                          <tr
                            key={base}
                            className="border-b border-white/5 last:border-0"
                          >
                            <td className="py-2.5 pr-4 font-medium">
                              1 {base}
                            </td>
                            {cols.map((v, i) => (
                              <td
                                key={i}
                                className="py-2.5 pr-4 text-right font-mono-data"
                              >
                                {v}
                              </td>
                            ))}
                          </tr>
                        );
                      },
                    )}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </main>
      </div>
    </div>
  );
}

/**
 * Readable number: thousands separators for big values, and for values
 * below 1 enough significant digits that tiny results (e.g. 1,000 LKR in
 * BTC = 0.0000371) never collapse to 0.
 */
function formatNum(n: number, digits = 4): string {
  if (!Number.isFinite(n)) return "—";
  const abs = Math.abs(n);
  if (abs >= 1000) {
    return n.toLocaleString("en-US", {
      maximumFractionDigits: Math.min(digits, 2),
      minimumFractionDigits: 0,
    });
  }
  if (abs > 0 && abs < 1) {
    return n.toLocaleString("en-US", {
      maximumSignificantDigits: Math.max(digits, 4),
    });
  }
  return n.toLocaleString("en-US", {
    maximumFractionDigits: digits,
    minimumFractionDigits: 0,
  });
}

/** "Crypto · 22:41:05" / "Currencies · Dec 1, 05:30" (+ stale marker). */
function SourceAge({
  label,
  s,
  timeOnly,
}: {
  label: string;
  s?: RateSourceStatus;
  timeOnly?: boolean;
}) {
  if (!s) return null;
  if (!s.available)
    return <span className="text-loss">{label} · unavailable</span>;
  const t = s.updatedAt ? new Date(s.updatedAt * 1000) : null;
  const when = !t
    ? "—"
    : timeOnly
      ? t.toLocaleTimeString()
      : t.toLocaleString(undefined, {
          month: "short",
          day: "numeric",
          hour: "2-digit",
          minute: "2-digit",
        });
  return (
    <span className={s.stale ? "text-gold" : undefined}>
      {label} · {when}
      {s.stale && " · not refreshing"}
    </span>
  );
}

/** Explains a missing or stale source in plain words. */
function SourceWarnings({
  data,
}: {
  data: NonNullable<ReturnType<typeof useConverterRates>["data"]>;
}) {
  const notes: string[] = [];
  if (data.fiat && !data.fiat.available)
    notes.push(
      "Currency rates (LKR, IDR, QAR, EUR…) are unavailable right now, so only crypto and USD conversions work. Retrying automatically.",
    );
  else if (data.fiat?.stale)
    notes.push(
      "Currency rates could not be refreshed; using the last rates received (see the time above). Retrying automatically.",
    );
  if (data.crypto && !data.crypto.available)
    notes.push(
      "Binance prices are unavailable right now, so only currency conversions work (USDT/USDC count as $1). Retrying automatically.",
    );
  else if (data.crypto?.stale)
    notes.push(
      "Binance prices could not be refreshed; using the last prices received.",
    );
  if (notes.length === 0) return null;
  return (
    <div className="card-surface card-in lg:col-span-12 flex items-start gap-2 border-gold/30 text-xs">
      <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-gold" />
      <div className="flex flex-col gap-1 text-muted-foreground">
        {notes.map((n) => (
          <span key={n}>{n}</span>
        ))}
      </div>
    </div>
  );
}
