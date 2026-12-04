# Project Brief — SS Neural

> Source of truth for the product, its current architecture and boundaries.

## What

**SS Neural** is a paper-first crypto trading dashboard with a React/Vite
frontend and a Python/FastAPI backend. It combines a transparent, deterministic
EMA/RSI/MACD strategy with a separate BTC/USDT 1-hour LSTM direction predictor.
The model prediction is displayed as research information; it does not drive
the strategy or execute trades.

## Who it is for

A trader who wants to inspect live market data, understand each rule-based
signal and its entry/stop/target, evaluate backtests, and monitor simulated
trade outcomes before considering any greater automation.

## Core goals

1. **Risk context first** — rule-based signals specify entry, stop and target
   using ATR-based risk levels.
2. **Honest, verifiable output** — distinguish live market data, rule-based
   backtests, persistent simulated trades and experimental ML predictions.
3. **Useful dashboard** — live charts, signals with their results, analytics,
   a persistent paper-trade portfolio and fiat/crypto conversion.
4. **Paper-first operation** — no private exchange keys or live order
   placement are part of the current trading flow.
5. **Explicit ML boundaries** — the LSTM is BTCUSDT/1h only, requires its own
   service, and remains informational until independently validated.

## Current architecture

- `frontend/`: React 19 + Vite SPA with Home, ML Insights (`/signals`),
  Analytics (backtest), Converter, Portfolio (the bot's real results) and
  Settings pages, behind a login.
- `backend/`: FastAPI service on port 8000 for Binance data, rule-based signals,
  analytics, PostgreSQL-backed paper trades, live ML evaluation and proxy APIs.
- PostgreSQL (port 5432): persistent storage for paper trades, user accounts
  and the ML prediction log; connection via `DATABASE_URL`. See
  [`database.md`](database.md).
- Hosting: Docker Compose (Caddy HTTPS, backend, predictor, PostgreSQL,
  daily backups); `DEPLOY.md`. Locally on Windows: `start_app.bat`.
- `ML_Model/api/`: separate TensorFlow LSTM prediction service, normally on
  port 8001.
- `memory-bank/`: canonical project documentation.

The browser calls the backend, not the model service directly. See
[`split-architecture.md`](split-architecture.md) for API and process boundaries.

## Explicit non-goals

- Live exchange order placement.
- Using model output as an input to rule-based signal generation, paper-trade
  entry or position management.
- Claiming the model is profitable based on its current validation score or
  short-run live accuracy.
- A deployed ML return regressor, price target or three-way UP/STEADY/DOWN
  classifier; those appear only in older research plans.
- A multi-strategy portfolio engine.

## Current success criteria

- Only signed-in users (a few personal accounts) can open the dashboard or
  call the API; all of them see the same data.
- Dashboard displays live Binance candles/prices/depth and rule-based signals.
- Strategy settings, backtests, analytics and outcome tracking work through
  the backend.
- Persistent paper-trade records remain available beyond the rolling
  backtest-candle window.
- The ML Insights page can display the latest BTCUSDT 1h LSTM prediction and
  report when its service or model is unavailable or out of date.
- The Portfolio page shows the bot's real paper record and whether it matches
  a backtest of the same period.
- The app can be hosted securely (HTTPS, only ports 80/443 public, secrets in
  `.env`, daily database backups) and runs continuously.
- Every hourly LSTM prediction is logged, checked against the next closed
  candle and summarised as live accuracy against a naive baseline.
- Converter can use current rates for supported fiat and crypto pairs.
- Model and strategy behavior are described accurately and separately.
