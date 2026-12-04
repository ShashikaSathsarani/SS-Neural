# System Patterns — SS Neural

> Architectural boundaries and patterns that should remain consistent.

## High-level shape

- **React/Vite frontend:** UI, browser API hooks, chart rendering and strategy
  parameter state.
- **FastAPI backend (port 8000):** market-data access, Python strategy,
  backtests, persistent simulated trades, converter endpoints and WebSocket
  relay.
- **LSTM service (port 8001):** TensorFlow model loading, feature engineering
  and BTCUSDT 1h inference. The main backend calls it through `ML_API_URL`.
- **PostgreSQL (port 5432):** persistent storage for paper trades and the ML
  prediction log, reached only through the backend's store modules.
- **No exchange execution:** paper trade records are simulated and no private
  Binance endpoints are used for orders.
- **Production edge (Docker):** Caddy serves the built frontend over HTTPS and
  forwards `/api` and `/ws` on the same address; only it is public. Backend,
  predictor and PostgreSQL run as private containers.

## Data flows

```text
Binance REST / WebSocket -> backend -> frontend market hooks and chart
Binance candles -> backend strategy -> signals/backtests -> dashboard
Background paper manager -> trade_store -> PostgreSQL trades -> /api/trades -> dashboard
                                                               -> /api/portfolio -> Portfolio page
                                                                  (account, per coin, live vs backtest)
Binance closed 1h candles -> LSTM API -> backend /api/ml/predict -> ML Insights page
ML evaluator (every 120 s) -> log prediction -> resolve with next Binance candle
  -> ml_eval_store -> PostgreSQL ml_* tables -> /api/ml/performance, /history -> ML Insights
Paper bot heartbeat (trade_manager.STATUS) -> /api/bot/status -> Settings page
FX API (cached 6 h) + Binance prices (cached 30 s) -> backend converter API -> Converter route
```

The browser never needs a direct connection to port 8001. Model output is
isolated from the strategy and paper-trading flows.

## Key patterns

### 1. Backend-owned strategy and market data

Python services own signal generation, indicators and backtests. Frontend
strategy parameters are persisted in the browser and passed to the strategy
endpoints (that browser's views only); the paper bot always uses
`strategy.DEFAULT_PARAMS`. The ML predictor uses its separately versioned
feature/model setup.

### 2. ML proxy and hourly prediction cache

`backend/app/services/ml.py` is an HTTP client, not the model itself. It calls
the standalone model API, caches predictions by UTC hour, coalesces concurrent
requests and surfaces service errors. The model service drops the still-forming
Binance candle and rejects feature windows with gaps or invalid values.

### 3. Paper trade persistence differs from backtest outcomes

`/api/outcomes` and `/api/analytics` recompute trades over a bounded candle
window (what the strategy *would have* done). The background paper-trade
manager instead records open/closed simulated trades in PostgreSQL (what the
bot *did*), so history does not disappear when candles scroll out of the
window; `/api/portfolio` compares the two for the same period. Neither flow
submits real orders.

### 4. Live feeds and polling

The backend relays Binance kline, ticker and depth WebSocket events. Frontend
hooks seed from REST and consume the stream for live chart/price/depth updates.
Analytics and outcome calculations poll REST because they are derived from
candle windows.

### 5. Honest model states

The ML card displays model scope, probabilities, confidence-threshold status,
regime, timestamps and disclaimer. It must show an explicit error or offline
state if the model API cannot respond; do not substitute a synthetic prediction.
The LSTM does not change rule signals, paper-trade decisions or execution.

### 6. Strategy-parameter store (per browser) vs bot defaults

The frontend's `params-store.ts` is the dashboard source for configurable
rule-based strategy parameters in that browser; `PARAM_LIMITS` /
`validateParams` keep values valid, and the Settings page shows defaults and
flags differences. The backend applies them as query overrides on strategy
endpoints. The paper bot ignores them and uses `DEFAULT_PARAMS`, and the UI
must say so. (Planned: one shared, server-side settings set; see
`progress.md`.) The LSTM uses its own fixed sequence/features and is not
coupled to those controls.

### 6b. Closed candles for decisions, live candle for exits

Signals (and backtests) are computed only on finished candles
(`strategy.closed_klines`). The forming candle is used only for "now" views:
the indicator snapshot, chart, and target/stop touches of existing trades.

### 7. Storage behind store modules and one connection pool

Only the store modules (`services/trade_store.py`, `services/ml_eval_store.py`,
`services/user_store.py`) contain SQL.
Both borrow connections from the shared pool in `app/db.py`
(`with connection() as conn:` = one transaction). Routes and background jobs
call store functions only, so the database can change (e.g. local PostgreSQL →
managed cloud PostgreSQL) without touching them. Store only what can't be
re-fetched or recomputed; market data and backtests stay live. See
[`database.md`](database.md).

### 8. Live model evaluation with bounded logs

`services/ml_evaluator.py` runs in the backend (not the browser), so
predictions are logged even with no page open. A prediction for candle T is
resolved only after candle T+1h closes, using the training target (next close >
predicted candle's close; ties = DOWN). Metrics are always shown next to a
naive baseline and a standard error. Detailed rows are folded into per-day
count summaries after 90 days, so the log stays bounded while all-time stats
stay exact.

### 9. Login gates access, not data

`services/auth.py` issues a JWT in an httpOnly, SameSite=Strict cookie after
an Argon2id password check; `require_user` protects every data router and the
WebSocket checks the same cookie. The frontend never handles the token:
`AuthProvider` asks `/api/auth/me`, `AuthGate` shows the login screen, and any
401 from `/api` returns the user to it. Accounts have no data of their own.

### 10. One backtest accounting everywhere

`strategy.backtest` / `summarize` / `equity_from_trades` define trade results
once: a signal with fewer than 60 candles after it and no TP/SL is **OPEN**
(marked to the latest close, excluded from statistics); after 60 candles it is
**TIMEOUT** (expired, a real closed trade). Statistics use closed trades (TP +
SL + expired), a win is R > 0, and equity is applied in **exit** order (trades
overlap). Analytics, Home Performance Summary and Portfolio all reuse these
functions, so their numbers agree. Colour win rates against break-even
1/(1+R:R), not 50%.

### 11. Show the age of live data; never crash on a failed feed

Live widgets say when their data stops being fresh (Order Book "No updates ·
Ns", ML Prediction "Out of date", Converter source ages, bot "last market
check"). Every REST seed checks `r.ok` and the shape (`Array.isArray`) before
storing data: an error body must leave a widget empty, not crash the page
(the Home page used to crash when Binance was unreachable).

### 12. Cache third-party data on the server

Shared backend caches protect rate-limited sources and keep pages fast:
ML prediction per UTC hour, converter currency rates 6 h and Binance prices
30 s (independent sources, last good value on failure, retry backoff),
portfolio live-vs-backtest 2 min.

### 13. Production configuration through the environment

`APP_ENV=production` (set by docker-compose) disables the API docs pages and
makes cookies `Secure` by default; secrets come only from `.env` files that
are gitignored, and Compose refuses to start without the required ones.
Run exactly one backend process.

## UI and code conventions

- Route modules live in `frontend/src/routes/`; API and shared types live in
  `frontend/src/lib/`.
- Backend API routes live in `backend/app/api/`; reusable business logic lives
  under `backend/app/services/`.
- Model inference and retraining files live under `ML_Model/api/`.
- Keep API JSON field names aligned with `frontend/src/lib/types.ts`.
- Keep the dashboard's fixed palette and existing component patterns.
