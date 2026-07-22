# Project Brief — SS Neural

> Source of truth for what this project is and why it exists.
> Other memory-bank files derive from this.

## What
**SS Neural** is an AI-assisted crypto trading dashboard built on
TanStack Start (SSR React) + Tailwind v4 + TradingView `lightweight-charts`.
It pulls live market data from Binance's public REST API and currently
runs a single, deliberately simple, low-risk rule-based strategy that
produces fully specified trades (entry + take-profit + stop-loss), while
the ML model track is planned as a separate paper-first upgrade.

## Who it's for
A solo trader who wants to start with the simplest possible automated
strategy, watch it on a clean dashboard, verify it works, and only then
graduate to live trading and more complex models.

## Core goals
1. **Low-risk first** — every signal defines Entry, Stop, and Take Profit
   with a fixed 2:1 reward-to-risk. No naked market calls.
2. **Honest & verifiable** — real Binance data, deterministic engine,
  full backtest + analytics. Any ML work must be labeled as planned or
  experimental until the trained model is actually wired in.
3. **Dashboard UX** — a premium bento UI on the user-supplied gold
   palette (`#0A0E1A` / `#111827` / `#C9A96E` / `#22C55E` / `#EF4444`).
4. **Paper-first** — runs in prediction/paper mode by default. Live
   order execution is a future milestone, not the starting point.

## Explicit non-goals (for now)
- Multi-strategy portfolio — only one strategy active.
- Live order placement (private Binance endpoints) — Settings has
  placeholder fields only.
- Short-timeframe scalping tuning — the engine acts on candle closes
  per interval, not sub-second ticks.
- Heavy ML / neural net training in the runtime path — the current engine
  is rule-based indicators, and any ML model must remain a separate,
  paper-first milestone until it is fully validated.

## Success criteria (current milestone)
- Dashboard renders live Binance candles, prices, and order book.
- Strategy engine emits qualified BUY/SELL with entry/TP/SL every
  crossover that passes EMA + RSI + MACD filters.
- Backtest produces realistic win rate, profit factor, expectancy,
  and a per-symbol breakdown.
- In-app toasts fire on TP/SL hits.
- `/analytics` page gives a full accuracy summary.
- Strategy params editable live from Settings, persisted to localStorage.
- ML milestone readiness: cleaned hourly dataset, 15-feature pipeline,
  UP / STEADY / DOWN labels, and a retraining plan that only uses
  already-closed candles.

## Next milestone candidates
- WebSocket real-time layer for chart + order book (display only).
- Telegram/Discord webhook notifications on trade resolution.
- Binance private REST (HMAC SHA256) + order-manager for live execution.
- ML upgrade track: plug the dual XGBoost classifier/regressor into the
  cleaned 1-hour feature pipeline, then retrain on a daily/weekly cadence
  using only completed candles.
