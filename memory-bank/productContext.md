# Product Context — SS Neural

> Why the product works this way from a user/problem perspective.

## The problem the user is solving
- Stock/crypto trading bots usually start too ambitious (deep learning,
  walk-forward optimization, multi-strategy ensembles). For a solo
  trader who's new to automation, that's risk piled on risk.
- The user wants a bot that is **simple enough to reason about**, with
  every trade fully specified (entry, stop, target) so nothing is
  ambiguous, and **low-risk** so failed signals can't destroy the
  account.
- The user wants visibility — to watch trades on a TradingView-style
  chart, see predictions, and read the strategy's accuracy, before
  ever putting real money on the line.

## How SS Neural answers that
- **One conservative strategy at the core.** EMA(12/26) crossover
  confirmed by RSI(14) and MACD, with ATR-sized stop and a fixed 2:1
  reward-to-risk. Easy to explain to anyone; no black box.
- **Every signal is a complete trade.** Entry, TP, SL, confidence,
  R:R. The user is never left wondering "OK, where do I get out?"
- **Paper mode default.** The bot predicts and backtests but does
  not place live orders. Switching to live trading is an opt-in later
  step that requires Binance API keys.
- **Dashboard-native.** Live candles, EMA overlays, signal markers,
  entry/TP/SL price lines, plus a "Trade Outcomes" feed and a full
  `/analytics` page so the user can audit accuracy, calibration, and
  per-symbol performance.

## User experience principles (enforced in UI)
- **Honest numbers.** No inflated "+127%" headline unless a backtest
  produced it. Empty / loading states replace fake data.
- **Direct pairing of decision + risk.** Signal cards never show a
  direction without its TP/SL.
- **Noise-free.** The marketing "TagCloud", "Upgrade", and fake
  "XGBoost" copy that came from the Lovable template were removed.
- **Single source of truth.** Strategy params live in one reactive
  store and are tuned from `/settings`; every dashboard component
  re-evaluates immediately.
- **Trade closure is observable.** TP/SL hits fire sonner toasts and
  appear in the outcomes feed — the user isn't required to stare at
  the chart to know a trade resolved.

## Brand & visual identity
- Name: **SS Neural** (formerly AlphaBot — renamed this session).
- Logo: `public/ss-neural-logo.jpg` (gold, minimalist vector). Used in
  the sidebar; intentionally removed from header/hero on user request.
- Palette is fixed (see `techContext.md`); gold accents signal
  "premium/active", green/red for profit/loss, muted slate for
  secondary text.

## What "AI" means here, honestly
- The "AI" in the brand is aspirational. The current engine is a
  deterministic rule-based system (technical indicators). Future
  versions may add an ML model on top — the `analyze()` function is
  pure and swappable, so an ML variant can replace or augment it
  without touching the dashboard.
- We do **not** claim "XGBoost" anywhere in the UI now. That was a
  leftover from the Lovable template and has been corrected.