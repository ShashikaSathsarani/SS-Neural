# Progress — SS Neural

> Chronological log of completed work. Newest at the top. Keep entries
> short — detail lives in the codebase and the other memory-bank files.

## Summary: 2026-12-01 to 2026-12-02

Two days took the app from a working local prototype to a reviewed, hostable
product. In order:

| Area | Result |
| --- | --- |
| Storage | SQLite → PostgreSQL (one pool; SQL only in store modules) |
| Access | Login for 2–3 personal accounts; sign-up off by default |
| Signals | Closed candles only (no repainting); bot trades live signals only |
| Home | Signal Engine results, Trade Outcomes rework, Order Book fixes, Strategies card removed |
| ML Insights | Renamed from "Signals"; prediction and live-performance cards made unambiguous; Signal History hidden |
| Analytics | Honest backtest accounting (open vs expired, combined equity, break-even colours) |
| Converter | Rate caching, independent sources with fallback, readable small values, attribution |
| Portfolio | Rebuilt as the bot's real results, with live vs backtest comparison |
| Settings | Fake cards removed; account + password change, validated per-browser strategy settings, bot status |
| Hosting | Docker stack (Caddy HTTPS, PostgreSQL, backups, retrain), production mode, `DEPLOY.md` |
| Bugs found by testing | Home crash during Binance outages; Order Book crash; phantom/backfilled trades; swap in converter; several misleading labels |

Decisions recorded for later: shared server-side strategy settings,
Analytics fees + longer history, LSTM threshold study, Order Book roadmap,
CI/CD (see Deferred backlog). The current state of every page is in
[`activeContext.md`](activeContext.md).

## Session log

### 2026-12-02 (Docker networks)
- `docker-compose.yml`: two named networks (user's design). `external`: web,
  backend. `internal`: backend, predictor, db, backup, retrain. Backend is
  the only bridge between them; Caddy can no longer reach PostgreSQL or the
  predictor. Not `internal: true` (would cut Binance access for predictor and
  retrain). Compose config validated; DEPLOY.md documents the networks and
  that Docker-published ports bypass `ufw` (use the cloud firewall).

### 2026-12-02 (.gitignore cleanup)
- Root `.gitignore` now also ignores: `.env.*` (except `.env.example`), any
  `.venv/`, `venv/`, `*.egg-info/`, test/lint caches,
  `docker-compose.override.yml`, and ML script outputs:
  `data/live/features_rolling.csv` (written by retrain, never read, 37 MB),
  `data/processed/btc_usdt_1h_regime_inputs.csv` (research output, 46 MB),
  `results/`, `logs/*` and `models/archive/*` (`.gitkeep` files kept).
- Kept tracked on purpose: `models/production/*`, `data/live/candles_rolling.csv`,
  `data/live/vol_threshold.json`, `data/processed/btc_usdt_1h_clean.csv`.
- 8 already-tracked files must be untracked once by the user
  (`git rm --cached`, files stay on disk): the predictor `.pyc`, the two CSVs
  above, `logs/retrain_log.csv` and the 4 files in `results/`.

### 2026-12-02 (Docker deployment)
- User chose Docker with a PostgreSQL container and Caddy for HTTPS.
- `docker-compose.yml` (root of AI_Trading_Bot): `db` (postgres:16-alpine,
  `pgdata` volume, healthcheck), `predictor` (ML image, models/ and data/
  mounted read-only), `backend` (APP_ENV=production, DATABASE_URL to `db`,
  ML_API_URL http://predictor:8001, needs db healthy), `web` (Caddy with the
  built frontend, ports 80/443 only public), `backup` (daily pg_dump to
  ./backups, keep 14 days), `retrain` (profile tools; runs as HOST_UID so
  files stay owned by the server user). Log rotation 5 x 10 MB. Required
  .env values (DOMAIN, POSTGRES_PASSWORD, JWT_SECRET) refuse to start if
  missing. Root `.env.example`, `.gitattributes` (LF for sh/Caddyfile/
  Dockerfiles), `.gitignore` (+ __pycache__, .env, backups/).
- Dockerfiles: `backend/Dockerfile` (python:3.12-slim, non-root, ONE uvicorn
  worker, --proxy-headers), `ML_Model/api/Dockerfile` + `requirements.txt`
  (tensorflow-cpu 2.22.0, keras 3.15.1 and scikit-learn 1.8.0 pinned to the
  saved model/scaler), `frontend/Dockerfile` (node:22 build -> caddy:2).
  `deploy/Caddyfile` (HTTPS for $DOMAIN, /api + /ws -> backend:8000, SPA
  fallback, security headers, immutable /assets cache), `deploy/backup.sh`.
- Backend: `APP_ENV=production` (config.py) turns off /docs, /redoc,
  /openapi.json (main.py) and makes cookies Secure by default.
- Bug found by the production test and fixed (`frontend/src/lib/ws.ts`):
  the Home page crashed ("This page didn't load") whenever Binance was
  unreachable: the candle loader stored the backend's error body as candles
  (`i.map is not a function`). Klines / ticker / tickers seeds now check
  `r.ok` and `Array.isArray`.
- Tested here: compose config valid + refuses missing secrets; real model
  loads/predicts on Linux with the pinned versions; predictor /health ok;
  backend deps on Python 3.12; production mode (docs 404, Secure+HttpOnly+
  SameSite=Strict cookie, data routes 401) with the built frontend on one
  address; all pages load; backup + restore verified (row counts equal).
  NOT testable here (sandbox blocks Docker Hub and GitHub): building the
  images and running Caddy itself; first real build is on the server.
- `DEPLOY.md`: server/region/firewall/DNS, Docker install, .env, start,
  accounts, monthly retrain cron, backups/restore, operations, monitoring.

### 2026-12-02 (Settings page rebuilt)
- Removed fakes: "Binance API Keys" (unconnected inputs inviting secrets in
  the browser; real keys would belong in backend .env) and "Bot Behavior"
  toggles (auto-execute, push alerts, paper trading: decoration only).
- Account card: name / email / last sign-in + change password.
  `POST /api/auth/password` (`api/auth.py`) uses new
  `auth.verify_current_password` (shares login lockout; wrong password = 400,
  not 401, so the frontend 401 handler doesn't sign the user out), validates
  length / different, bumps session_version (other sessions signed out) and
  re-issues this browser's cookie. `lib/auth.tsx`: `changePassword`.
- Strategy Settings: says clearly they are per browser and the bot uses the
  defaults; default shown per field, changed fields highlighted + banner;
  `PARAM_LIMITS` + `validateParams` in `lib/params-store.ts` (ranges, whole
  numbers, EMA fast < slow, RSI floor < ceiling); applied on blur / Enter
  (Esc undoes), invalid values never applied; break-even win rate shown.
- Paper bot card (read-only): `trade_manager.STATUS` heartbeat (startedAt,
  lastCheckAt, lastCheckOk, lastError) + `GET /api/bot/status`
  (`api/bot.py`): running/stale (no check for 3 polls), coins, timeframe,
  live window, 60-candle expiry, poll interval, open positions, server
  default params. Real switch "Trade pop-ups" (`lib/prefs.ts`, per browser;
  `useTradeCloseToasts` respects it without replaying old trades).
- Tests: `tests/test_bot_status.py` (2); 41 backend tests pass. HTTP checks:
  wrong / short / same password rejected (400), unauthenticated 401, change
  keeps this session and signs out the other, old password then fails.

### 2026-12-01 (Portfolio page rebuilt: the bot's real results)
- Old page was duplicates (Performance Summary, single-coin backtest equity,
  Signal Engine) plus fakes (Strategy Activity, Strategies). Rebuilt as the
  paper bot's real results; pages now: Home = now, ML Insights = model,
  Analytics = what the strategy WOULD have done, Portfolio = what the bot DID.
- `backend/app/services/portfolio.py` (new): `account()` = $10,000 paper
  account from closed bot trades (2% risk, exit order) + `summarize` stats;
  `compare_symbol()` = bot trades vs backtest of the same closed 1h candles
  and DEFAULT_PARAMS from the first bot trade (clamped to the last ~41 days,
  1000 candles, after 100 warm-up): matched / missed (bot offline?) / extra /
  different outcome; `compare_total()`.
- `backend/app/api/portfolio.py` (new): `GET /api/portfolio` -> bot, account,
  comparison (cached 120 s); registered in `main.py` (signed in only).
- `frontend/src/routes/portfolio.tsx` (rewritten): 8 account tiles, paper
  equity curve, Market Watch (click filters history), per-coin table, live vs
  backtest card with verdict + details, trade history with coin/status
  filters, open trades first with live R, 50 per page.
- `cards.tsx`: removed `StrategiesCard`, `RadialActivityCard`,
  `LiveEquityCard`, `BacktestMetricsRow`; `EquityCurveCard` gained `title` /
  `emptyText`; Home Trade Outcomes link -> "View all" (/portfolio).
- `api.ts`: `usePortfolio`, `PortfolioResponse` and comparison types.
- Tests: `tests/test_portfolio.py` (4). 39 backend tests pass. Browser test
  with seeded trades: the planted missed / extra / different-outcome trades
  were each detected.

### 2026-12-01 (Converter: caching, fallback, small numbers)
- `backend/app/api/converter.py`: shared caches per source. Currency rates
  (open.er-api.com, updates once a day, rate limited, attribution required)
  kept 6 h; Binance prices kept 30 s. On failure the last good rates are
  served (`stale`) and retries back off (20 min currencies, 30 s crypto).
  Sources are independent (crypto works when currencies are down and vice
  versa); 502 only if neither has ever loaded. Response adds `fiat` /
  `crypto` status (available, updatedAt = source time, fetchedAt, stale,
  error) and `attribution`.
- `frontend/src/routes/converter.tsx`: values < 1 shown with significant
  digits (1,000 LKR -> 0.00003684 BTC; was 0); header shows real ages
  ("Crypto · 23:19", "Currencies · Dec 1, 05:30") and the required "Rates By
  Exchange Rate API" link; warning card when a source is down/stale;
  unavailable selected currency stays visible as "LKR (unavailable)";
  negative amounts rejected; swap writes a plain number (thousands
  separators made the number box reject it).
- `frontend/src/lib/api.ts`: `RateSourceStatus`, extended `ConverterRates`.
- Tests: `tests/test_converter.py` (5). 35 backend tests pass.

### 2026-12-01 (Strategy Analytics: honest backtest accounting)
- `backend/app/services/strategy.py`:
  - `backtest`: a signal with fewer than 60 candles after it and no TP/SL is
    now OPEN (outcome "open", R marked to the latest close), not TIMEOUT.
    TIMEOUT (expired) trades are closed trades and now step the equity curve.
  - New `equity_from_trades(trades, start=10000, risk=0.02)`: equity in
    EXIT-time order (trades overlap), used per symbol and for the portfolio.
  - `summarize`: all statistics use closed trades (TP + SL + expired); a win
    is R > 0. winRate = wins / closed; winRateAll = TP hit rate; expectancy,
    avg win/loss, best/worst, profit factor, streaks (exit order), R buckets
    and confidence bands all exclude open trades and include expired ones.
    perSymbol adds closed/open/tp/sl/expired.
  - Also affects Home "Performance Summary" (uses backtest winRate / return).
- `backend/app/api/analytics.py`: response adds `portfolio` (one equity curve
  for all symbols combined).
- `frontend/src/routes/analytics.tsx`: combined equity curve (was the curve
  of the symbol with most trades + the best symbol's return); win rate
  coloured against break-even 1/(1+R:R) (33% at 2:1) not 50%; per-symbol
  "TP / SL / Exp." and "Open" columns (removed "Status"); ledger shows date
  + time, open trades as "open" with "now +xR"; "Timeout" -> "Expired".
- `EquityCurveCard` (cards.tsx): optional subtitle; y-axis one decimal.
- Tests: `tests/test_backtest_accounting.py` (4 new); updated
  `test_backtest_timeout_is_a_closed_trade`. 30 backend tests pass.
- Still to do on this page: trading fees (default 0.1% per side, "after
  fees") and longer history (2,000+ candles, paged) with win-rate margin.

### 2026-12-01 (ML Live Performance card)
- `frontend/src/components/MLPerformanceCard.tsx`:
  - History column "Candle" -> "Predicted candle" showing the predicted hour
    (open+1h to open+2h, local time), matching the ML Prediction card.
  - Opens on "All time" (was 7 days). For 24h / 7 days the warning now says
    those periods can never hold enough predictions to judge the model and
    points to 30 days / All time; the 500-prediction message stays for those.
  - Accuracy turns green/red only when the gap to the baseline exceeds 2
    standard errors; otherwise it says "not clearly different from baseline".
  - "Signals only" shows its +/- margin (computed in the frontend).
- `MLPredictionCard.tsx`: "see Live Accuracy" -> "see Live Performance".
- `backend/app/services/ml_eval_store.py`: the definition text no longer calls
  the base candle the "predicted candle" (wording only; needs a backend
  restart to show).
- Tested with ~620 simulated hourly predictions (all four periods).

### 2026-12-01 (ML Prediction card clarity)
- `frontend/src/components/MLPredictionCard.tsx`:
  - "Candle" (the open time of the candle the model used, easily misread as
    the predicted hour) replaced by "Predicting HH:MM–HH:MM candle",
    "Vs close" and "Result in N min" (ticks every 30 s).
  - Out-of-date banner: if no new prediction arrives within 3 min after the
    predicted candle closes, the card warns and dims (it used to keep showing
    the last prediction silently). A failed refresh before then shows a
    one-line notice.
  - Threshold shown as "signal at >=55% (provisional)" with a tooltip: 0.55
    came from the LR/XGB research (Stage 10) and is untested for the LSTM.
  - Short confidence labels (Moderate / High / Very high / Low: no signal)
    computed in the frontend; the predictor's long label is no longer shown.
- Open: choose an LSTM-specific threshold ("Stage 13c").
- Signals page: Signal History card hidden by request. Its code moved
  unchanged to `frontend/src/components/SignalHistoryCard.tsx` (not rendered);
  `routes/signals.tsx` now shows only the two ML cards. API functions
  (`useSignals`, `fetchSignals`) and the backend `/api/signals` are unchanged.
  To restore: render `<SignalHistoryCard />` in a `lg:col-span-12` cell.
- Sidebar: the `/signals` page is now labelled "ML Insights" (URL unchanged);
  every sidebar icon shows its name as a hover tooltip (`title`).

### 2026-12-01 (Order Book card fixes)
- `OrderBookCard` (`frontend/src/components/cards.tsx`):
  - Size bars are scaled to the largest order on screen (was `amount x 8%`,
    which filled every bar for SOL/BNB/XRP).
  - "Price (USDT)" / "Amount (<coin>)" headings; both sides now use the same
    layout (price left, amount right, bar from the right).
  - Spread shown in dollars and as a percentage of the mid price.
  - Live / "No updates · Ns" status: rows dim after 5 s without an update.
- `useDepthStream` (`frontend/src/lib/ws.ts`): each snapshot carries
  `receivedAt`; switching coin clears the old book.
- Home page (`frontend/src/routes/index.tsx`): removed the illustrative
  `StrategiesCard` (hard-coded fake strategies and $ profits). Signal Engine,
  Trade Outcomes and Order Book now share the row 4/4/4; on tablets the first
  two sit side by side and Order Book takes its own row. Fixed Performance
  Summary being squeezed into 1 of 6 columns on tablets (`md:col-span-6`).
  `StrategiesCard` was later removed with the Portfolio rebuild.
- Not changed (by choice): price decimals still fixed at 2; still 10
  updates/second.
- Decision: order book stays display only; it is **not** a bot filter.
  It predicts seconds to minutes (trades last hours), can be spoofed, and
  Binance has no historical book, so it can't be backtested.
  Taker-buy volume (in candles, backtestable) is the better first filter
  candidate if one is ever needed.

### 2026-12-01 (live-only paper trading, Trade Outcomes card)
- Paper bot no longer backfills: `trade_manager.is_live_signal` /
  `LIVE_WINDOW_CANDLES = 2`; logs OPENED trades. New
  `scripts/find_backfilled_trades.py` (report / `--delete`).
- `Trade.to_dict` adds `id`, `interval` and `signal.closeTime` (entry time);
  `strategy.INTERVAL_SECONDS`.
- Trade Outcomes card: counters over all closed trades + Expired, total R,
  win rate; expired trades grey with real R; entry times at candle close;
  open positions with TP/SL/live R/candles elapsed; one-line rows
  (TP/SL/Expired price, entry → exit); pop-ups for new/closed bot trades on any
  coin from `/api/trades` (removed the `/api/outcomes` poll); link renamed
  "Strategy backtest".
- Tests: `tests/test_live_trading.py` (5; 26 total pass). Live replay on
  PostgreSQL over 400 simulated hours: fresh start with 9 old signals saved 0
  trades (old code 5); 4 new signals -> 4 trades, each within 60 s of the close,
  outcomes identical to the backtest. Headless-Chrome check of the card and of
  the pop-ups (none on load, "New BUY trade", "Take profit hit").

### 2026-12-01 (closed-candle signals, Signal Engine status)
- Fixed repainting: signals are generated on closed candles only
  (`strategy.closed_klines`, `closeTime` kept from Binance) in `/api/signals`,
  `/api/analytics`, `/api/outcomes` and the paper-trade manager; exits still
  see the forming candle. Signals gain `closeTime` (entry time).
- `/api/signals` adds `latestStatus` (`strategy.signal_status`) and
  `lastClosedTime`. Signal Engine card: status badge (Active / Hit take profit
  / Hit stop loss / Expired), age, current price and R, candles to expiry,
  "Entered at candle close", "Now:" indicators, recent signals with dates.
  Signals page shows entry time.
- `scripts/find_phantom_trades.py` (+ `trade_store.delete_trades`).
- Order Book card no longer crashes the Home page when the depth request
  fails.
- Tests: new `tests/test_closed_candles.py` (9 tests; 21 total pass);
  integration checks on PostgreSQL (bot ignores forming-candle cross, opens it
  after close at the close price; endpoints; phantom script incl. mismatched
  re-open); UI checked in headless Chrome.

### 2026-12-01 (login / authentication)
- Added accounts for access control only (all users share the same data):
  `users` table, Argon2id password hashes, JWT in an httpOnly SameSite=Strict
  cookie, every data route + `/ws` protected, invite-code sign-up
  (`SIGNUP_CODE`), failed-login lockout, `session_version` revocation.
- New: `services/user_store.py`, `services/auth.py`, `api/auth.py`,
  `scripts/manage_users.py`, `scripts/ensure_jwt_secret.py`,
  `frontend/src/lib/auth.tsx`, `frontend/src/components/LoginPage.tsx`;
  updated `main.py`, `config.py`, `ws/broadcaster.py`, `pyproject.toml`
  (PyJWT, argon2-cffi), `__root.tsx`, `TopNav.tsx`, `.env.example`,
  `start_app.bat`.
- Verified on PostgreSQL 16: 26 HTTP/WebSocket checks (401 without login,
  forged/`alg=none`/expired tokens rejected, cookie flags, same-message +
  similar timing for unknown emails, invite code, duplicate email, lockout,
  shared data), password reset and disable sign out existing sessions,
  backend refuses to start without `JWT_SECRET`; headless-Chrome UI login /
  error / sign-out flow; existing 12 backend tests pass; frontend
  `tsc` + `vite build` pass.

### 2026-12-01 (SQLite → PostgreSQL migration)
- Moved backend persistence to PostgreSQL: new `backend/app/db.py` (shared
  psycopg 3 pool, dict rows, clear connection errors), `trade_store.py` and
  `ml_eval_store.py` rewritten with unchanged signatures, `DATABASE_URL` read
  from `backend/.env` (template `.env.example`), pool opened/closed in
  `main.py`.
- Tables: `trades`, `ml_predictions`, `ml_daily_summary`, `ml_meta`
  (`REAL` → `DOUBLE PRECISION`, identity ids, `JSONB`, `BOOLEAN`).
- Added `backend/scripts/migrate_sqlite_to_pg.py` (idempotent, keeps trade
  ids, prints row-count comparison) and a PostgreSQL check in
  `start_app.bat`. No docker-compose/DB container yet (user's decision).
- Verified on PostgreSQL 16 with password auth: trade store identical to the
  SQLite version, ML metrics/trimming/evaluator identical, migration
  reproduces identical trades/history/performance; wrong password, unknown
  database and stopped server each give a specific error.
- Working copy had no `backend/data/`, so the database started empty.
- Added `memory-bank/database.md`; updated memory bank and READMEs.

### 2026-11-29/30 (live ML evaluation, launcher, integration fixes)
- Added live evaluation: `services/ml_evaluator.py` (log → resolve against the
  next closed candle → daily trim), `services/ml_eval_store.py`,
  `/api/ml/history`, `/api/ml/performance`, `MLPerformanceCard` on `/signals`.
  Retention: 90 days detail, then per-day summaries kept 730 days; all-time
  stats verified identical through trimming.
- Added `start_app.bat` / `stop_app.bat`; the launcher finds the user's venv
  (`SS Neurel\.venv`), checks ML/backend/frontend packages and the model,
  and opens three service windows.
- Fixes: research-CSV column rename in `14_rolling_retrain.py --bootstrap`
  (was 0 rows); predictor fetches 1000 candles (was always 422) and
  preloads/warms the model at startup (first request timed out);
  `backend/pyproject.toml` package discovery limited to `app*`; backend ML
  client replaced (hourly cache, 60 s timeout, offline vs slow errors).
- Frontend `tsc --noEmit` and `vite build` passed; backend checked against a
  stand-in predictor and with the real server.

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

## Latest validation (2026-12-02)
- Backend `pytest` → 41 passed (strategy, indicators, closed candles, live
  trading, backtest accounting, converter caching, portfolio, bot heartbeat).
- Frontend `npx tsc --noEmit` → clean; `npm ci && npm run build` from a clean
  copy → built.
- Production mode on Python 3.12 with the built frontend on one address:
  docs 404, `Secure; HttpOnly; SameSite=Strict` cookie, data routes 401
  without login, all pages load; real LSTM model loads/predicts with
  tensorflow-cpu 2.22.0 / keras 3.15.1 / scikit-learn 1.8.0; backup +
  restore reproduce identical row counts. Docker images themselves not built
  here (no Docker Hub access).

## Historical validation snapshot (2026-07-02)
- Frontend `npx tsc --noEmit` → clean.
- Frontend `npx vite build` → built successfully.
- Backend `pytest` → 12 passed.
- Backend `from app.main import app` → imports cleanly.

These results predate the current LSTM integration and are retained as a
historical record; they are not validation of the latest working tree.

## Current repo layout
```
AI_Trading_Bot/
  backend/          FastAPI: market data, strategy + backtests, paper bot,
                    login, portfolio, bot status, converter, ML proxy + evaluator
    app/db.py       shared PostgreSQL connection pool
    scripts/        manage_users, ensure_jwt_secret, migrate_sqlite_to_pg,
                    find_phantom_trades, find_backfilled_trades
    tests/          41 pytest tests
    Dockerfile      production image (one uvicorn worker)
    .env.example    local settings template (real .env is gitignored)
  frontend/         React 19 + Vite; Home, ML Insights (/signals), Analytics,
                    Converter, Portfolio, Settings; Dockerfile = build + Caddy
  ML_Model/api/     LSTM predictor, rolling retrain, model files;
                    Dockerfile + requirements.txt (pinned TF/Keras/sklearn)
  deploy/           Caddyfile (HTTPS + /api,/ws proxy), backup.sh
  memory-bank/      project, architecture, model and database documentation
  docker-compose.yml  production stack; .env.example = its settings template
  DEPLOY.md         step-by-step hosting guide
  start_app.bat / stop_app.bat   local one-click start/stop (Windows)
  README.md, .gitignore, .gitattributes
```

## Deferred backlog
- Telegram/Discord webhook notifications on trade resolution.
- Live execution: signed Binance REST (HMAC SHA256) + order-manager +
  execution-risk guards; API keys in backend `.env`, never in the browser
  (the fake Settings "API keys" / "Auto-execute" controls were removed
  2026-12-02).
- Evaluate the LSTM with cost-aware, out-of-sample tests before considering
  any strategy integration; do not blend it into trading decisions meanwhile.
- **Shared, changeable strategy settings (planned, user postponed
  2026-12-02).** Today the bot always uses `strategy.DEFAULT_PARAMS`; the
  Settings page values live in each browser and only change that browser's
  views. Agreed design for later:
  - one shared settings set in PostgreSQL (e.g. `strategy_settings` single
    row: params JSONB, updated_at, updated_by) plus a `strategy_settings_history`
    audit table; `GET` / `PUT` endpoints (signed in), with the same validation
    as the frontend (`PARAM_LIMITS`, EMA fast < slow, RSI floor < ceiling)
    enforced server-side;
  - the bot (`trade_manager._tick`) reads the saved settings each check, so a
    change applies within a minute, no restart; open trades keep their own
    TP/SL; new settings apply to new signals only;
  - every page (chart markers, Signal Engine, Analytics, Portfolio) uses the
    shared settings instead of the per-browser `params-store`, so what users
    see = what the bot trades; shared by all accounts, page shows who changed
    it and when; "Reset to defaults" kept;
  - each trade stores the settings it was opened with (new column, JSONB);
  - Portfolio live-vs-backtest compares only since the last settings change,
    backtested with the current settings;
  - "Test these settings" button on Settings: backtest the unsaved values and
    show them next to the current ones before saving (guard against tuning
    to recent results / overfitting);
  - coins and timeframe stay fixed (1h; BTC, ETH, SOL, BNB) for now; could be
    made changeable the same way later.
- Strategy Analytics: trading fees (default 0.1% per side, "after fees") and
  longer history (2,000+ candles, paged) with a win-rate margin of error.
- ML: choose an LSTM-specific confidence threshold ("Stage 13c"); first step
  agreed: a threshold table (coverage + hit rate +/- error per threshold) from
  the live prediction log on the ML Live Performance card.
- Optional: generate TS types from `openapi.json` to prevent drift.
- Alembic migrations for the PostgreSQL schema.
- Docker: DONE 2026-12-02 (see entry above). Still open: GitHub Actions
  CI/CD (tests + image build on push), optional managed PostgreSQL (only
  DATABASE_URL changes), off-server backup copies automated.
- Move the LSTM from TensorFlow to PyTorch when moving to larger models (the
  user's laptop has an NVIDIA GPU; TensorFlow has no native-Windows GPU).
- Order Book roadmap:
  - next: correct price decimals per coin (tick size); buy-vs-sell pressure
    bar over all 20 levels; slow the stream to 1 update/s (`@depth20@1000ms`,
    ~10x less cloud bandwidth);
  - later: record pressure with each bot trade (data only) and compare win
    rate after 100+ trades before using it as a filter or ML input;
  - optional: depth chart, large-order ("wall") highlighting.
- Cloud region must be outside the US (Binance blocks US IPs) or switch to
  Binance.US.
