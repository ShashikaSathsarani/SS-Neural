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
- **Paper mode only.** A background bot trades new signals as they happen
  (never backfilled), records them persistently and checks their TP/SL
  outcomes. No live orders are placed. The **Portfolio** page shows this real
  record as a $10,000 paper account and compares it with a backtest of the
  same period, so the user can see whether live behaviour matches the tests.
- **Dashboard-native.** Live candles, EMA overlays, signal markers,
  entry/TP/SL price lines, plus a "Trade Outcomes" feed and a full
  Analytics page (backtest) so the user can audit win rate against
  break-even, calibration and per-symbol performance.
- **Separate ML research signal.** A BTCUSDT 1h LSTM prediction is
  shown on the **ML Insights** page (`/signals`) with probabilities, which
  candle it predicts and when the result is known, regime and a clear
  research disclaimer. It does not control strategy trades.
- **Live track record for the model.** Every prediction is checked against
  what the market actually did, and the ML Live Performance card shows
  accuracy with its margin of error next to the baseline it must beat, so the
  model's real-world quality is visible rather than assumed.
- **Practical market utility.** `/converter` converts supported fiat and
  crypto currencies using current public FX and Binance price data.
- **Private by default.** Sign-in for a few personal accounts; everyone sees
  the same data. Hosted with HTTPS so it runs (and trades on paper) 24/7.

## User experience principles (enforced in UI)
- **Honest numbers.** No inflated "+127%" headline unless a backtest
  produced it. Empty / loading states replace fake data; illustrative cards
  (fake strategies, strategy activity, unconnected API-key fields and
  toggles) were removed in the 2026-12-01/02 review.
- **Say how old the data is.** Live widgets warn when their feed stops and
  show source ages; a failed feed leaves a widget empty, never crashes a page.
- **Uncertainty shown with the number.** Win rates and accuracies come with
  their margin of error or sample size, and are only coloured good/bad when
  the difference is real.
- **Direct pairing of decision + risk.** Signal cards never show a
  direction without its TP/SL.
- **Noise-free.** The marketing "TagCloud", "Upgrade", and fake
  "XGBoost" copy that came from the Lovable template were removed.
- **Clear about whose settings apply.** Strategy params live in one
  reactive per-browser store tuned from `/settings`; that browser's views
  re-evaluate immediately, while the paper bot keeps the defaults, and the
  page says so. (Shared server-side settings are planned.)
- **Trade closure is observable.** New and closed bot trades fire sonner
  pop-ups (switchable per browser in Settings) and appear in the outcomes
  feed — the user isn't required to stare at the chart to know a trade
  resolved.

## Brand & visual identity
- Name: **SS Neural** (formerly AlphaBot — renamed this session).
- Logo: `public/ss-neural-logo.jpg` (gold, minimalist vector). Used in
  the sidebar; intentionally removed from header/hero on user request.
- Palette is fixed (see `techContext.md`); gold accents signal
  "premium/active", green/red for profit/loss, muted slate for
  secondary text.

## What "AI" means here, honestly
- The product now includes an integrated TensorFlow/Keras LSTM direction
  predictor for BTCUSDT on 1h candles. It predicts from closed candles and
  displays up/down probabilities; the threshold-filtered result may be
  `NO_SIGNAL`.
- The LSTM is informational only. The rule-based engine remains the sole
  source of trading signals, backtests and simulated trade decisions.
- Current recorded validation balanced accuracy is about 53%; the 0.55
  confidence threshold is provisional and fees can exceed the measured edge.
  The model is experimental, not a profitability claim or financial advice.
- The standalone model API and backend proxy are separate processes so the
  main API does not need TensorFlow. The UI shows unavailable/error states
  rather than inventing predictions when the model service is offline.