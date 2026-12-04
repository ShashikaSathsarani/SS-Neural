import { createFileRoute, Link } from "@tanstack/react-router";
import { useMemo, useState } from "react";
import { Sidebar } from "@/components/Sidebar";
import { TopNav } from "@/components/TopNav";
import { EquityCurveCard, WatchlistCard } from "@/components/cards";
import { usePortfolio, useTrades } from "@/lib/api";
import type { CompareBrief, CompareRow, PortfolioResponse } from "@/lib/api";
import { useManyTickerStream } from "@/lib/ws";
import { DEFAULT_PARAMS } from "@/lib/types";
import type { BacktestTrade } from "@/lib/types";
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  GitCompare,
  History,
  Wallet,
  XCircle,
} from "lucide-react";

export const Route = createFileRoute("/portfolio")({
  component: PortfolioPage,
});

/**
 * Portfolio: what the paper-trading bot ACTUALLY did (the Analytics page is
 * what the strategy WOULD have done). Data: /api/portfolio (account,
 * live vs backtest) and /api/trades (full history).
 */

// The bot trades with the default strategy settings (not the browser's).
const RR = DEFAULT_PARAMS.rrRatio;
const BREAK_EVEN = 100 / (1 + RR);
const HISTORY_PAGE = 50;

const coin = (s: string) => s.replace("USDT", "");
const STATUS_LABEL: Record<string, string> = {
  TARGET: "TP",
  STOP: "SL",
  TIMEOUT: "expired",
  OPEN: "open",
};
const statusLabel = (s: string) => STATUS_LABEL[s] ?? s.toLowerCase();
const signed = (n: number, d = 2) => `${n >= 0 ? "+" : ""}${n.toFixed(d)}`;
const usd = (n: number) =>
  n.toLocaleString("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 2 });
const price = (n: number) =>
  n.toLocaleString("en-US", { maximumFractionDigits: n >= 100 ? 2 : 4 });
function when(sec: number) {
  return new Date(sec * 1000).toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

/** R of an open trade at the live price (same formula as the bot). */
function liveR(t: BacktestTrade, last: number | undefined) {
  if (last === undefined) return null;
  const risk = Math.abs(t.signal.entry - t.signal.stop);
  if (risk === 0) return 0;
  return t.signal.direction === "BUY"
    ? (last - t.signal.entry) / risk
    : (t.signal.entry - last) / risk;
}

function PortfolioPage() {
  const { data, error, loading } = usePortfolio();
  const { data: tradesData } = useTrades(undefined, 60_000, 5000);
  const tickers = useManyTickerStream(data?.bot.symbols ?? ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT"]);
  const lastPrice = useMemo(() => {
    const m: Record<string, number> = {};
    for (const t of tickers ?? []) if (t.lastPrice) m[t.symbol] = parseFloat(t.lastPrice);
    return m;
  }, [tickers]);
  const [coinFilter, setCoinFilter] = useState<string>("ALL");

  const trades = tradesData?.all ?? [];
  const hasTrades = (data?.account.summary.trades ?? 0) > 0;

  return (
    <div className="flex min-h-screen w-full">
      <Sidebar />
      <div className="min-w-0 flex-1">
        <TopNav />
        <main className="grid grid-cols-1 gap-4 px-6 pb-8 md:grid-cols-6 lg:grid-cols-12">
          <Header data={data} />

          {error && !data && (
            <div className="card-surface card-in md:col-span-6 lg:col-span-12 text-sm text-loss">
              Couldn’t load the portfolio: {error}
            </div>
          )}
          {loading && !data && (
            <div className="card-surface card-in md:col-span-6 lg:col-span-12 py-12 text-center text-sm text-muted-foreground">
              Loading the bot’s trades…
            </div>
          )}

          {data && <AccountTiles data={data} />}

          {data && (
            <div className="md:col-span-6 lg:col-span-8">
              <EquityCurveCard
                title="Paper Account Equity"
                equity={data.account.equity.length > 1 ? data.account.equity : []}
                totalReturnPct={data.account.totalReturnPct}
                emptyText="No closed trades yet: the curve starts with the bot’s first closed trade."
                subtitle={`$10,000 start · ${(data.account.riskPerTrade * 100).toFixed(0)}% risk per trade · real bot trades in the order they closed`}
              />
            </div>
          )}
          <div className={data ? "md:col-span-6 lg:col-span-4" : "md:col-span-6 lg:col-span-12"}>
            <WatchlistCard onSelect={(s) => setCoinFilter(data?.bot.symbols.includes(s) ? s : "ALL")} />
          </div>

          {data && hasTrades && (
            <PerCoinCard data={data} onSelect={setCoinFilter} selected={coinFilter} />
          )}
          {data && hasTrades && <CompareCard data={data} />}
          {data && (
            <HistoryCard
              trades={trades}
              symbols={data.bot.symbols}
              coinFilter={coinFilter}
              setCoinFilter={setCoinFilter}
              lastPrice={lastPrice}
            />
          )}
        </main>
      </div>
    </div>
  );
}

function Header({ data }: { data: PortfolioResponse | null }) {
  const syms = data?.bot.symbols.map(coin).join(", ") ?? "BTC, ETH, SOL, BNB";
  return (
    <div className="card-surface card-in md:col-span-6 lg:col-span-12">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <div className="grid h-10 w-10 place-items-center rounded-xl bg-gold/10">
            <Wallet className="h-5 w-5 text-gold" />
          </div>
          <div>
            <h1 className="font-display text-xl font-bold">Portfolio</h1>
            <p className="mt-1 text-xs text-muted-foreground">
              What the paper-trading bot actually did · {syms} ·{" "}
              {data?.bot.interval ?? "1h"} · default strategy settings ·{" "}
              {RR}:1 R:R
              {data?.bot.firstTradeAt
                ? ` · first trade ${new Date(data.bot.firstTradeAt * 1000).toLocaleDateString()}`
                : ""}
              . For what the strategy would have done, see{" "}
              <Link to="/analytics" className="underline decoration-dotted underline-offset-2 hover:text-gold">
                Analytics
              </Link>
              .
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}

function Tile({
  label,
  value,
  hint,
  tone,
}: {
  label: string;
  value: string;
  hint?: string;
  tone?: "profit" | "loss" | "gold";
}) {
  const cls =
    tone === "profit" ? "text-profit" : tone === "loss" ? "text-loss" : tone === "gold" ? "text-gold" : "";
  return (
    <div className="card-surface card-in flex flex-col gap-1 md:col-span-3 lg:col-span-3">
      <div className="text-[10px] uppercase tracking-widest text-muted-foreground">{label}</div>
      <div className={`font-display text-2xl font-bold ${cls}`}>{value}</div>
      {hint && <div className="text-[10px] font-mono-data text-muted-foreground">{hint}</div>}
    </div>
  );
}

function AccountTiles({ data }: { data: PortfolioResponse }) {
  const a = data.account;
  const s = a.summary;
  const closed = s.closed;
  const totalR = s.expectancyR * closed;
  const tone = (good: boolean) => (closed === 0 ? undefined : good ? "profit" : "loss");
  return (
    <>
      <Tile
        label="Paper balance"
        value={usd(a.balance)}
        hint={`${signed(a.totalReturnPct, 1)}% since start`}
        tone={tone(a.balance >= a.startEquity)}
      />
      <Tile
        label="Total R"
        value={`${signed(totalR)}R`}
        hint={`${closed} closed trade${closed === 1 ? "" : "s"}`}
        tone={tone(totalR >= 0)}
      />
      <Tile
        label="Win rate"
        value={closed ? `${s.winRate.toFixed(1)}%` : "—"}
        hint={`break-even ≈ ${BREAK_EVEN.toFixed(0)}% · TP ${s.wins} · SL ${s.losses} · exp. ${s.timeouts}`}
        tone={tone(s.winRate >= BREAK_EVEN)}
      />
      <Tile
        label="Open positions"
        value={String(s.open)}
        hint={s.open ? "shown at the top of the history" : "none right now"}
        tone="gold"
      />
      <Tile
        label="Expectancy"
        value={closed ? `${signed(s.expectancyR)}R` : "—"}
        hint="average R per closed trade"
        tone={tone(s.expectancyR >= 0)}
      />
      <Tile
        label="Profit factor"
        value={
          !closed ? "—" : s.profitFactor === null ? "—" : s.profitFactor === Infinity ? "∞" : s.profitFactor.toFixed(2)
        }
        hint="won ÷ lost (in R)"
        tone={tone((s.profitFactor ?? 0) >= 1)}
      />
      <Tile
        label="Max drawdown"
        value={`${a.maxDrawdownPct.toFixed(1)}%`}
        hint="largest fall from a peak"
        tone={closed ? "loss" : undefined}
      />
      <Tile
        label="Best / worst"
        value={closed ? `${signed(s.bestTradeR, 1)} / ${signed(s.worstTradeR, 1)}R` : "—"}
        hint={`longest streaks: ${s.maxWinStreak} wins · ${s.maxLossStreak} losses`}
      />
    </>
  );
}

function PerCoinCard({
  data,
  onSelect,
  selected,
}: {
  data: PortfolioResponse;
  onSelect: (s: string) => void;
  selected: string;
}) {
  const per = data.account.summary.perSymbol;
  return (
    <div className="card-surface card-in md:col-span-6 lg:col-span-12">
      <h3 className="mb-1 text-sm font-semibold">By coin</h3>
      <p className="mb-3 text-[11px] text-muted-foreground">
        Click a coin to filter the trade history below.
      </p>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[720px] text-left text-sm">
          <thead className="text-[11px] uppercase tracking-wider text-muted-foreground">
            <tr className="border-b">
              <th className="py-2 pr-4">Coin</th>
              <th className="py-2 pr-4 text-right">Trades</th>
              <th className="py-2 pr-4 text-right">Open</th>
              <th className="py-2 pr-4 text-right">Win rate</th>
              <th className="py-2 pr-4 text-right">Total R</th>
              <th className="py-2 pr-4 text-right">Avg R</th>
              <th className="py-2 pr-4 text-right">TP / SL / Exp.</th>
            </tr>
          </thead>
          <tbody>
            {data.bot.symbols.map((sym) => {
              const p = per.find((x) => x.symbol === sym);
              const active = selected === sym;
              return (
                <tr
                  key={sym}
                  onClick={() => onSelect(active ? "ALL" : sym)}
                  className={`cursor-pointer border-b border-white/5 last:border-0 ${active ? "bg-gold/5" : "hover:bg-white/[0.02]"}`}
                >
                  <td className="py-3 pr-4 font-medium">{sym.replace("USDT", "/USDT")}</td>
                  {!p ? (
                    <td colSpan={6} className="py-3 pr-4 text-xs text-muted-foreground">
                      No trades yet
                    </td>
                  ) : (
                    <>
                      <td className="py-3 pr-4 text-right font-mono-data">{p.trades}</td>
                      <td className="py-3 pr-4 text-right font-mono-data text-gold">{p.open}</td>
                      <td className="py-3 pr-4 text-right font-mono-data">
                        {p.closed ? (
                          <span className={p.winRate >= BREAK_EVEN ? "text-profit" : "text-loss"}>
                            {p.winRate.toFixed(0)}%
                          </span>
                        ) : (
                          <span className="text-muted-foreground">—</span>
                        )}
                      </td>
                      <td className={`py-3 pr-4 text-right font-mono-data ${p.totalR >= 0 ? "text-profit" : "text-loss"}`}>
                        {signed(p.totalR)}
                      </td>
                      <td className="py-3 pr-4 text-right font-mono-data text-muted-foreground">
                        {p.closed ? p.avgR.toFixed(2) : "—"}
                      </td>
                      <td className="py-3 pr-4 text-right font-mono-data">
                        <span className="text-profit">{p.tp}</span>
                        <span className="text-muted-foreground"> / </span>
                        <span className="text-loss">{p.sl}</span>
                        <span className="text-muted-foreground"> / {p.expired}</span>
                      </td>
                    </>
                  )}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function CompareCard({ data }: { data: PortfolioResponse }) {
  const c = data.comparison;
  const [open, setOpen] = useState(false);
  if (!c) return null;
  const t = c.total;
  const clean = t.missed === 0 && t.extra === 0 && t.outcomeMismatches === 0;
  const wr = (x: number | null) => (x === null ? "—" : `${x.toFixed(0)}%`);
  const days = c.windowEnd ? Math.max(1, Math.round((c.windowEnd - c.windowStart) / 86400)) : null;
  const rowCells = (r: { backtest: CompareRow["backtest"]; live: CompareRow["live"]; matched: number }, missed: number, extra: number, diff: number) => (
    <>
      <td className="py-2.5 pr-4 text-right font-mono-data">
        {r.backtest.trades} <span className="text-muted-foreground">/</span> {r.live.trades}
      </td>
      <td className="py-2.5 pr-4 text-right font-mono-data">{r.matched}</td>
      <td className={`py-2.5 pr-4 text-right font-mono-data ${missed ? "text-gold" : "text-muted-foreground"}`}>{missed}</td>
      <td className={`py-2.5 pr-4 text-right font-mono-data ${extra ? "text-gold" : "text-muted-foreground"}`}>{extra}</td>
      <td className={`py-2.5 pr-4 text-right font-mono-data ${diff ? "text-gold" : "text-muted-foreground"}`}>{diff}</td>
      <td className="py-2.5 pr-4 text-right font-mono-data">
        {wr(r.backtest.winRate)} <span className="text-muted-foreground">/</span> {wr(r.live.winRate)}
      </td>
      <td className="py-2.5 pr-4 text-right font-mono-data">
        {signed(r.backtest.totalR, 1)} <span className="text-muted-foreground">/</span> {signed(r.live.totalR, 1)}
      </td>
    </>
  );
  const details: { label: string; items: (CompareBrief & { sym: string; note?: string })[] }[] = [
    {
      label: "Missed: the backtest traded these, the bot did not (was it offline?)",
      items: c.symbols.flatMap((r) => r.missed.map((m) => ({ ...m, sym: r.symbol }))),
    },
    {
      label: "Extra: the bot traded these, the backtest did not (settings or data changed?)",
      items: c.symbols.flatMap((r) => r.extra.map((m) => ({ ...m, sym: r.symbol }))),
    },
    {
      label: "Different outcome: same trade, different result",
      items: c.symbols.flatMap((r) =>
        r.outcomeMismatches.map((m) => ({
          time: m.time,
          direction: m.direction,
          status: m.live.status,
          rMultiple: m.live.rMultiple,
          sym: r.symbol,
          note: `bot ${statusLabel(m.live.status)} ${signed(m.live.rMultiple)}R · backtest ${statusLabel(m.backtest.status)} ${signed(m.backtest.rMultiple)}R`,
        })),
      ),
    },
  ].filter((d) => d.items.length > 0);

  return (
    <div className="card-surface card-in md:col-span-6 lg:col-span-12">
      <div className="mb-1 flex items-center gap-2">
        <GitCompare className="h-4 w-4 text-gold" />
        <h3 className="text-sm font-semibold">Live vs backtest</h3>
      </div>
      <p className="mb-3 text-[11px] text-muted-foreground">
        The bot’s trades next to a backtest of the same coins, candles and settings from{" "}
        {new Date(c.windowStart * 1000).toLocaleDateString()}
        {days ? ` (${days} day${days === 1 ? "" : "s"})` : ""}. Matched = both took the trade.
        {c.clamped && " The comparison covers the most recent ~41 days of candles only."}
      </p>
      <div
        className={`mb-3 flex items-start gap-2 rounded-xl p-3 text-xs ${clean ? "bg-profit/10 text-profit" : "bg-gold/10 text-gold-light"}`}
      >
        {clean ? <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" /> : <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />}
        <span>
          {clean
            ? "Live trading matches the backtest for this period: same trades, same results."
            : [
                t.missed && `${t.missed} backtest trade${t.missed === 1 ? " was" : "s were"} not taken by the bot`,
                t.extra && `${t.extra} bot trade${t.extra === 1 ? " is" : "s are"} not in the backtest`,
                t.outcomeMismatches && `${t.outcomeMismatches} trade${t.outcomeMismatches === 1 ? "" : "s"} ended differently`,
              ]
                .filter(Boolean)
                .join(" · ") + ". See the details below."}
        </span>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[820px] text-left text-sm">
          <thead className="text-[11px] uppercase tracking-wider text-muted-foreground">
            <tr className="border-b">
              <th className="py-2 pr-4">Coin</th>
              <th className="py-2 pr-4 text-right">Trades (backtest / bot)</th>
              <th className="py-2 pr-4 text-right">Matched</th>
              <th className="py-2 pr-4 text-right">Missed</th>
              <th className="py-2 pr-4 text-right">Extra</th>
              <th className="py-2 pr-4 text-right">Different</th>
              <th className="py-2 pr-4 text-right">Win rate (bt / bot)</th>
              <th className="py-2 pr-4 text-right">Total R (bt / bot)</th>
            </tr>
          </thead>
          <tbody>
            {c.symbols.map((r) => (
              <tr key={r.symbol} className="border-b border-white/5">
                <td className="py-2.5 pr-4 font-medium">{r.symbol.replace("USDT", "/USDT")}</td>
                {rowCells(r, r.missed.length, r.extra.length, r.outcomeMismatches.length)}
              </tr>
            ))}
            <tr className="font-semibold">
              <td className="py-2.5 pr-4">All coins</td>
              {rowCells(t, t.missed, t.extra, t.outcomeMismatches)}
            </tr>
          </tbody>
        </table>
      </div>
      {Object.keys(c.errors).length > 0 && (
        <p className="mt-2 text-[11px] text-loss">
          Couldn’t load candles for {Object.keys(c.errors).map(coin).join(", ")}; those coins are not compared.
        </p>
      )}
      {details.length > 0 && (
        <div className="mt-3">
          <button onClick={() => setOpen(!open)} className="text-[11px] font-semibold text-gold hover:text-gold-light">
            {open ? "Hide details" : "Show details"}
          </button>
          {open && (
            <div className="mt-2 flex flex-col gap-3 text-xs">
              {details.map((d) => (
                <div key={d.label}>
                  <div className="mb-1 text-muted-foreground">{d.label}</div>
                  <ul className="flex flex-col gap-0.5 font-mono-data">
                    {d.items.slice(0, 20).map((m) => (
                      <li key={`${m.sym}-${m.time}`}>
                        {when(m.closeTime ?? m.time + 3600)} · {coin(m.sym)} ·{" "}
                        <span className={m.direction === "BUY" ? "text-profit" : "text-loss"}>{m.direction}</span>
                        {" · "}
                        {m.note ?? `${statusLabel(m.status)} ${signed(m.rMultiple)}R`}
                      </li>
                    ))}
                    {d.items.length > 20 && <li className="text-muted-foreground">…and {d.items.length - 20} more</li>}
                  </ul>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

const STATUS_FILTERS = [
  ["ALL", "All"],
  ["OPEN", "Open"],
  ["TARGET", "TP"],
  ["STOP", "SL"],
  ["TIMEOUT", "Expired"],
] as const;

function HistoryCard({
  trades,
  symbols,
  coinFilter,
  setCoinFilter,
  lastPrice,
}: {
  trades: BacktestTrade[];
  symbols: string[];
  coinFilter: string;
  setCoinFilter: (s: string) => void;
  lastPrice: Record<string, number>;
}) {
  const [statusFilter, setStatusFilter] = useState<string>("ALL");
  const [shown, setShown] = useState(HISTORY_PAGE);
  const rows = useMemo(() => {
    const f = trades.filter(
      (t) =>
        (coinFilter === "ALL" || t.signal.symbol === coinFilter) &&
        (statusFilter === "ALL" || t.status === statusFilter),
    );
    // Open positions first, then newest entries first.
    return f.sort((a, b) =>
      (a.status === "OPEN") !== (b.status === "OPEN") ? (a.status === "OPEN" ? -1 : 1) : b.signal.time - a.signal.time,
    );
  }, [trades, coinFilter, statusFilter]);

  const pill = (active: boolean) =>
    `rounded-md px-2 py-1 text-xs font-medium transition ${active ? "bg-gold text-primary-foreground" : "text-muted-foreground hover:text-white"}`;

  return (
    <div className="card-surface card-in md:col-span-6 lg:col-span-12">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <History className="h-4 w-4 text-gold" />
          <h3 className="text-sm font-semibold">Trade history</h3>
          <span className="text-xs text-muted-foreground">
            {rows.length} of {trades.length} trades
          </span>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex items-center gap-1 rounded-lg border bg-background/40 p-1">
            {["ALL", ...symbols].map((s) => (
              <button key={s} onClick={() => { setCoinFilter(s); setShown(HISTORY_PAGE); }} className={pill(coinFilter === s)}>
                {s === "ALL" ? "All" : coin(s)}
              </button>
            ))}
          </div>
          <div className="flex items-center gap-1 rounded-lg border bg-background/40 p-1">
            {STATUS_FILTERS.map(([k, label]) => (
              <button key={k} onClick={() => { setStatusFilter(k); setShown(HISTORY_PAGE); }} className={pill(statusFilter === k)}>
                {label}
              </button>
            ))}
          </div>
        </div>
      </div>

      {trades.length === 0 ? (
        <p className="py-8 text-center text-sm text-muted-foreground">
          The bot hasn’t opened any trades yet. It opens a trade only when a new signal appears on a
          just-closed 1h candle, so the first one can take hours or days.
        </p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[960px] text-left text-sm">
            <thead className="text-[11px] uppercase tracking-wider text-muted-foreground">
              <tr className="border-b">
                <th className="py-2 pr-4">Entered</th>
                <th className="py-2 pr-4">Exited</th>
                <th className="py-2 pr-4">Coin</th>
                <th className="py-2 pr-4">Dir</th>
                <th className="py-2 pr-4 text-right">Entry</th>
                <th className="py-2 pr-4 text-right">Exit</th>
                <th className="py-2 pr-4 text-right">TP</th>
                <th className="py-2 pr-4 text-right">SL</th>
                <th className="py-2 pr-4 text-right">Result</th>
                <th className="py-2 pr-4 text-right">R</th>
              </tr>
            </thead>
            <tbody>
              {rows.slice(0, shown).map((t) => {
                const isOpen = t.status === "OPEN";
                const r = isOpen ? liveR(t, lastPrice[t.signal.symbol]) : t.rMultiple;
                return (
                  <tr key={t.id ?? `${t.signal.symbol}-${t.signal.time}`} className={`border-b border-white/5 last:border-0 ${isOpen ? "bg-gold/[0.03]" : "hover:bg-white/[0.02]"}`}>
                    <td className="py-2.5 pr-4 font-mono-data text-xs text-muted-foreground">
                      {when(t.signal.closeTime ?? t.signal.time)}
                    </td>
                    <td className="py-2.5 pr-4 font-mono-data text-xs text-muted-foreground">
                      {isOpen ? "—" : when(t.exitTime)}
                    </td>
                    <td className="py-2.5 pr-4">{coin(t.signal.symbol)}</td>
                    <td className={`py-2.5 pr-4 ${t.signal.direction === "BUY" ? "text-profit" : "text-loss"}`}>
                      {t.signal.direction}
                    </td>
                    <td className="py-2.5 pr-4 text-right font-mono-data">{price(t.signal.entry)}</td>
                    <td className="py-2.5 pr-4 text-right font-mono-data">{isOpen ? "—" : price(t.exitPrice)}</td>
                    <td className="py-2.5 pr-4 text-right font-mono-data text-profit">{price(t.signal.target)}</td>
                    <td className="py-2.5 pr-4 text-right font-mono-data text-loss">{price(t.signal.stop)}</td>
                    <td className="py-2.5 pr-4 text-right text-xs">
                      {t.status === "TARGET" ? (
                        <span className="text-profit"><CheckCircle2 className="mr-1 inline h-3.5 w-3.5" />TP</span>
                      ) : t.status === "STOP" ? (
                        <span className="text-loss"><XCircle className="mr-1 inline h-3.5 w-3.5" />SL</span>
                      ) : isOpen ? (
                        <span className="text-gold"><Clock className="mr-1 inline h-3.5 w-3.5" />Open</span>
                      ) : (
                        <span className="text-muted-foreground"><Clock className="mr-1 inline h-3.5 w-3.5" />Expired</span>
                      )}
                    </td>
                    <td
                      className={`py-2.5 pr-4 text-right font-mono-data ${isOpen ? "text-muted-foreground" : "font-semibold"} ${!isOpen && t.rMultiple > 0 ? "text-profit" : !isOpen && t.rMultiple < 0 ? "text-loss" : ""}`}
                      title={isOpen ? "Still open: R at the live price, not final" : undefined}
                    >
                      {r === null ? "—" : `${isOpen ? "now " : ""}${signed(r)}R`}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          {rows.length > shown && (
            <div className="py-3 text-center">
              <button onClick={() => setShown(shown + HISTORY_PAGE)} className="text-xs font-semibold text-gold hover:text-gold-light">
                Show {Math.min(HISTORY_PAGE, rows.length - shown)} more
              </button>
            </div>
          )}
          {rows.length === 0 && (
            <p className="py-6 text-center text-xs text-muted-foreground">No trades match these filters.</p>
          )}
        </div>
      )}
    </div>
  );
}
