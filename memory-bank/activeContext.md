# Active Context — SS Neural

> What's currently true and what's the next move. Update after every
> session so the next agent knows where to pick up.

## Recent Changes
- **2026-07-05 (fix chart dragging)**: Fixed lightweight-charts zoom/pan dragging issue. Prevents `fitContent()` from firing on every forming candle websocket tick or data poll; it now only executes when switching symbol or interval.

## Current state
**SS Neural** is a separated-architecture AI trading dashboard:
- **`backend/`** — FastAPI + pandas/numpy. Owns the strategy engine,
  Binance REST + WebSocket relay, analytics aggregation, and an `ml.py`
  plug point for a future trained model.
- **`frontend/`** — React 19 + Vite SPA. Calls the backend over REST
  (polling) and is wired for `/ws` (relay shipped, not yet used by the
  chart). TanStack Router in SPA mode, Tailwind v4, Recharts,
  lightweight-charts (TradingView).
- **`memory-bank/`** — repo-root project context.
- **`README.md`** — explains both halves + strategy + run steps.

The legacy `bot-strat-central/` (TanStack Start SSR) has been **deleted**.
A stale copy of `memory-bank/` that lived inside it is gone with it; the
canonical memory bank is at the repo root.

## What works end-to-end
- Live Binance candles, 24h tickers, order book depth (REST polling).
- Strategy engine (`backend/app/services/strategy.py`) — EMA(12/26) +
  RSI(14) + MACD + ATR, fixed 2:1 R:R, 2% risk/trade.
- Candle chart with EMA overlays, signal markers, entry/TP/SL price
  lines (TradingView `lightweight-charts` v5 API).
- Signal card, signals history page (multi-symbol), portfolio with
  backtest + equity curve, settings with live strategy-param tuning.
- Live TP/SL notifications via sonner toasts (`useOutcomes` polling).
- `/analytics` page: win rate, profit factor, expectancy, streaks,
  outcome donut, R-multiple histogram, confidence calibration,
  per-symbol table, full trade ledger.
- Sidebar nav: Home, Signals, Analytics, Portfolio, Settings.
- Logo mounted in the sidebar only (removed from header/hero on user
  request). Sidebar is `sticky top-0`.
- Palette pinned to the exact brief hex codes.
- Strategy params stored on the frontend (localStorage
  `ssneural.strategyParams.v1`) and forwarded as query params; backend
  honours overrides via `params_from_query()`.

## Important recent decisions
- **Architecture split**: TanStack Start SSR → separate Python backend
  + React SPA frontend. Frontend and backend communicate only over the
  documented REST + WS contract.
- **Rename**: AlphaBot → SS Neural everywhere (titles, OG meta,
  localStorage key, avatar initials "SS").
- **Logo policy**: `frontend/public/ss-neural-logo.jpg` is used **only
  in the sidebar**. Header uses a text wordmark; hero has no logo. Do
  not re-add the logo to header/hero without explicit user request.
- **Backtest honesty**: open trades are not sold into the equity curve.
  `SignalStatus` distinguishes `OPEN`/`TARGET`/`STOP`/`TIMEOUT`.
- No fake "XGBoost" copy — strategy is honestly described as rule-based
  EMA·RSI·MACD. `ml.py` is an empty plug for a future trained model.
- ML roadmap is now defined: closed-candle-only hourly features,
  UP / STEADY / DOWN labels from the next hour, a return regressor for
  target close estimation, and periodic retraining from accumulated
  labelled rows.

## Known limitations / honest disclaimers
- **Chart, ticker, and order book are now real-time** via the backend
  WebSocket relay. The forming candle updates tick-by-tick from
  Binance's kline stream; the price cards and order book stream live.
  See `frontend/src/lib/ws.ts`.
- **Strategy analytics/outcomes still poll** (60-90s). These are
  backtest results recomputed by the backend — the trade-off is
  acceptable since backtests don't change tick-by-tick.
- **No live trading.** Signed Binance REST not wired; Settings has
  API-key inputs as placeholders only. Paper mode by design.
- `StrategiesCard` and `RadialActivityCard` are still illustrative
  aggregates, not per-strategy backtest outputs.
- Single strategy only; no multi-symbol portfolio simulator across
  the backtest equity (per-symbol is shown separately on `/analytics`).

## Validation snapshot (this session)
- Frontend: `npx tsc --noEmit` clean; `npx vite build` → built (~979 kB
  JS / 33 kB CSS bundle).
- Backend: 12 pytest tests pass; `from app.main import app` imports
  cleanly; OpenAPI lists all 7 REST endpoints + `/ws`.
- Live maths parity with the original TS engine verified on synthetic +
  live BTC/1h data.

## Suggested next move
Pick one of:
1. Wire the backend `/ws` relay into the frontend chart/ticker/depth
   hooks (replace polling, finally honest real-time).
2. Telegram/Discord webhook notifications on trade resolution
   (complements the in-app toasts).
3. Live execution scaffold (signed Binance REST, HMAC SHA256,
   order-manager, wire the Settings "Auto-execute" toggle).
4. Build the ML data/training pipeline: raw Binance fetch, cleaning,
   15-feature generation, next-hour labels, time-based split, and model
   persistence before wiring `services/ml.py`.

Ask the user before proceeding — they have not chosen.
