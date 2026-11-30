# Progress — SS Neural

> Chronological log of completed work. Newest at the top. Keep entries
> short — detail lives in the codebase and the other memory-bank files.

## Session log

### 2026-11-29 (integrated LSTM and product feature documentation)
- Documented the deployed BTCUSDT 1h LSTM prediction path: separate
  TensorFlow API, backend proxy, per-hour prediction cache and Signals-page card.
- Recorded the model's scope and limitations: 48 hourly steps, 35 features,
  about 52.98% validation balanced accuracy and a provisional 0.55 threshold.
- Updated architecture and product docs for persistent SQLite paper trades,
  the converter, and the separation between ML predictions and strategy trades.
- Corrected stale docs that described ML as a placeholder or the production
  model as a dual XGBoost direction/return system.
- Documentation-only update; tests were not run.

### 2026-07-19 (ML restart, audit, and outcome-label pivot)
- Reset ML artifacts and retrained from scratch on rebuilt datasets.
- Added strict validation scripts and completed 200-random-row feature/label audit.
  - Result: 0 mismatches on features and labels (only floating-point noise).
- Added cost-aware labeling support and horizon support (`horizon_bars`) across ML pipeline.
- Tested 1h/3h/6h horizon variants under walk-forward and untouched holdout.
- Added binary direction workflow and binary walk-forward validation script.
  - Binary walk-forward report generated with 22 folds.
- Added backtest `entry_mode` and re-ran close vs next-open execution check.
  - Real differences exist but impact on final PnL is tiny in this setup.
- Added backtest `min_pred_return` gate (confidence + return magnitude filter).
  - Improves selectivity but can reduce trade count heavily.
- Implemented outcome-target/stop label redesign:
  - New dataset builder for trade-outcome-aligned labels.
  - Patched train/evaluate flow with `--respect-existing-labels` to prevent relabel overwrite.
  - Trained and backtested outcome-label model end-to-end.
- Net state:
  - Engineering integrity checks passed.
  - Strategy still negative in realistic holdout backtests.
  - Primary bottleneck appears to be tradable edge, not data-processing correctness.

### 2026-07-05 (fix chart dragging)
- Fixed lightweight-charts zoom/pan dragging issue by preventing `fitContent()` from firing on every forming candle websocket tick or data poll.
- Introduced `lastFittedRef` tracking state to ensure `fitContent()` is only executed when switching symbol or interval.
- Verified TypeScript compilation and Vite build succeeded.

### 2026-07-02 (finalization pass)
- **Deleted `bot-strat-central/`** (legacy TanStack Start SSR app, 365 MB).
  All functionality has been split into `frontend/` + `backend/`; the
  legacy app was kept only as a backup during the refactor and is no
  longer needed.
- Deleted the empty `shared/` folder (planned during the split, never
  populated; the Pydantic ↔ TS contract is documented in
  `memory-bank/split-architecture.md` instead).
- Deleted the root `package-lock.json` stub (orphan artifact).
- Cleared Python caches: `__pycache__/`, `.pytest_cache/`,
  `*.egg-info/` under `backend/`.
- Cleared `frontend/dist/` (build artifact).
- Added root `.gitignore` (covers `.venv/`, `__pycache__/`, OS cruft,
  defers to per-half ignores for the rest).
- Verified final state:
  - Frontend `npx tsc --noEmit` clean; `npx vite build` passes.
  - Backend 12 pytest tests pass; `from app.main import app` imports
    cleanly.
- Updated `memory-bank/activeContext.md` and this file to reflect the
  cleaned-up repo (no more references to `bot-strat-central/` as
  active).

### 2026-07-02 (split architecture)
- Split the app into a separate **Python backend** and **React SPA
  frontend**, leaving TanStack Start SSR behind.
- **Frontend** (`frontend/`): Vite + React 19 + TanStack Router (SPA
  mode) + Tailwind v4 + lightweight-charts + Recharts. Vite proxies
  `/api` and `/ws` to `http://localhost:8000` in dev.
- **Backend** (`backend/`): FastAPI + pandas/numpy. Ported the strategy
  engine from TS verbatim — `indicators.py` (EMA/Wilder RSI/ATR/MACD/SMA/
  slope), `strategy.py` (`analyze`/`backtest`/`snapshot`/`summarize`/
  `DEFAULT_PARAMS`/`params_from_query`), `binance.py` (async httpx REST
  client), and the then-placeholder `ml.py` (`predict()` for a future
  sklearn/torch integration at that point in the project history).
- Added `app/ws/broadcaster.py`: `/ws` endpoint relaying Binance
  combined streams to all connected frontend clients, with refcounted
  upstream sockets and backoff reconnect.
- Pinned the API contract (`/api/market/*`, `/api/signals`,
  `/api/outcomes`, `/api/analytics`, `/ws`) and the Pydantic ↔ TS type
  alignment; backend serialises NaN → null so the frontend's JS-side
  checks keep working.
- Frontend strategy-param store forwarded as query params to backend so
  `/settings` still tunes everything live.
- All UI components, palette, hero, sidebar (logo only), TradeOutcomes
  card, `/analytics` page, and the 5 routes ported intact.
- Backend: 12 pytest tests pass; OpenAPI registers all endpoints +
  `/ws`; backtest maths parity verified vs. the legacy TS engine on
  synthetic + live BTC/1h.
- Moved `memory-bank/` to repo root; added
  `memory-bank/split-architecture.md` documenting the new layout and
  API contract.
- Wrote repo-root `README.md` with run instructions (PowerShell +
  Unix) for both halves.

### 2026-07-02 (earlier same day, before split)
- Built the original strategy engine in TS under `bot-strat-central/`
  (`indicators.ts`, `strategy.ts`) — EMA/RSI/MACD + ATR-sized stops,
  2:1 R:R, confidence blend, `summarize` returning full stats.
- Pinned palette to exact hex codes; removed Lovable runtime reporters.
- Candle chart with EMA overlays + signal markers + TP/SL price lines.
- Real backtest-driven `SignalCard`/`EquityCurveCard`/`BacktestMetricsRow`.
- New `/analytics` page + `useOutcomes` toast-tracking hook + sonner.
- Reactive strategy-param store (`params-store.ts`) wired into
  `/settings`.
- Renamed AlphaBot → SS Neural everywhere.
- Added the user's logo (`public/ss-neural-logo.jpg`), sized PNG
  favicons, sidebar logo placement, sticky sidebar.
- Removed logo from header + hero on user request; tightened favicon.

## Historical validation snapshot (2026-07-02)
- Frontend `npx tsc --noEmit` → clean.
- Frontend `npx vite build` → built successfully.
- Backend `pytest` → 12 passed.
- Backend `from app.main import app` → imports cleanly.

These results predate the current LSTM integration and are retained as a
historical record; they are not validation of the latest working tree.

## Current repo layout
```
backend/       FastAPI + strategy/data APIs, persistent paper trades and ML proxy
frontend/      React 19 + Vite; Home, Signals, Analytics, Converter,
               Portfolio and Settings routes
ML_Model/api/  LSTM inference API, rolling retraining workflow and model artifacts
memory-bank/   project and model documentation
.gitignore
README.md
```

## Deferred backlog
- Telegram/Discord webhook notifications on trade resolution.
- Live execution: signed Binance REST (HMAC SHA256) + order-manager +
  wire the Settings "Auto-execute" toggle + API keys + execution-risk
  guards.
- Evaluate the LSTM with cost-aware, out-of-sample tests before considering
  any strategy integration; do not blend it into trading decisions meanwhile.
- Replace illustrative `StrategiesCard` / `RadialActivityCard` with real
  per-strategy backtest outputs once a second strategy is added.
- Optional: generate TS types from `openapi.json` to prevent drift.