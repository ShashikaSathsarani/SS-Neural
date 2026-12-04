# Architecture — SS Neural

## Runtime services

### Local development (Windows, `start_app.bat`)

```text
Browser -> Vite dev server (5173) --proxy /api, /ws--> FastAPI backend (8000) --- Binance REST / WebSocket
                                                         |  DATABASE_URL (backend/.env)
                                                         |    -> PostgreSQL (local install, 5432)
                                                         |  ML_API_URL (http://localhost:8001)
                                                         v
                                                 LSTM prediction API (8001) --- Binance REST
```

### Production (Docker Compose: `docker-compose.yml`, guide `DEPLOY.md`)

```text
Internet --HTTPS 443 / 80--> web (Caddy: built frontend + TLS certificate)
                               | /api/*, /ws  (same address: the login cookie is SameSite=Strict)
                               v
                             backend (FastAPI, APP_ENV=production, ONE worker) --- Binance
                               |   DATABASE_URL -> db (postgres:16, volume pgdata)
                               |                   ^-- backup (daily pg_dump -> ./backups)
                               v   ML_API_URL=http://predictor:8001
                             predictor (TensorFlow CPU; models/ + data/ mounted read-only)
                             retrain (monthly via cron: docker compose run --rm retrain)
```

Only `web` publishes ports (80/443). Two Docker networks (since 2026-12-02):
**`external`** = `web` + `backend`; **`internal`** = `backend`, `predictor`,
`db`, `backup`, `retrain`. The backend is the only container on both, so the
public-facing `web` cannot reach the database or the predictor (which has no
login). `internal` is a normal bridge, not `internal: true`, because the
predictor and the retrain must download candles from Binance.
Production mode turns off `/docs`, `/redoc` and `/openapi.json` and makes the
session cookie `Secure`. Exactly one backend process: the paper bot, ML
evaluator, login lockout and caches live in it.

The browser uses the backend as its API boundary. The separate TensorFlow
process keeps a large ML runtime out of the ordinary backend; the backend's
other routes keep working when the model service is offline. PostgreSQL must
be reachable before the backend starts (Compose waits for its health check).

## Repository layout

```text
frontend/                 React 19 + Vite dashboard (Dockerfile: build -> Caddy)
  src/components/         Cards, chart, navigation, ML cards, LoginPage, SignalHistoryCard (hidden)
  src/lib/                REST/WebSocket clients, types, auth, params-store, prefs
  src/routes/             Home, ML Insights (/signals), Analytics (backtest), Converter,
                          Portfolio (real paper-bot results), Settings
backend/                  FastAPI app and service layer (Dockerfile)
  app/api/                 HTTP routes (auth, market, signals, analytics, outcomes, trades,
                           portfolio, bot, converter, ml)
  app/services/            Binance, indicators, strategy, trade manager/store, portfolio,
                           auth/user store, ML proxy, ML evaluator + evaluation store
  app/db.py                Shared PostgreSQL connection pool
  app/ws/                  Binance WebSocket relay
  scripts/                 manage_users, ensure_jwt_secret, migrate_sqlite_to_pg,
                           find_phantom_trades, find_backfilled_trades
  tests/                   pytest suite
  .env.example             Local settings template (.env is gitignored)
ML_Model/api/              Standalone LSTM service and retraining (Dockerfile, requirements.txt)
deploy/                    Caddyfile, backup.sh
docker-compose.yml         Production stack; .env.example = its settings
DEPLOY.md                  Hosting guide
memory-bank/               Project documentation
start_app.bat / stop_app.bat  Local one-click start/stop of the three services
```

## API contract

### Backend (port 8000)

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/auth/config` | Whether sign-up is enabled (open) |
| POST | `/api/auth/signup`, `/api/auth/login`, `/api/auth/logout` | Accounts and session cookie (open) |
| GET | `/api/auth/me` | Current user |
| POST | `/api/auth/password` | Change own password (needs current one; signs out other sessions, keeps this one) |
| GET | `/api/bot/status` | Paper bot heartbeat: coins, timeframe, default settings, last market check, last error |
| GET | `/api/market/klines`, `/ticker`, `/tickers`, `/depth` | Binance market data |
| GET | `/api/signals` | Rule-based signals (closed candles only), latest signal + its live status, snapshot |
| GET | `/api/analytics` | Backtest summaries, per-symbol reports and trade ledger |
| GET | `/api/outcomes` | Rolling-window open/resolved outcomes |
| GET | `/api/trades` | Persistent paper-trade history from PostgreSQL |
| GET | `/api/trades/summary` | Persistent trade counts and win rate |
| GET | `/api/portfolio` | Paper account from real bot trades ($10k, 2% risk), closed-trade stats per coin, live vs backtest comparison (cached 2 min) |
| GET | `/api/converter/rates` | Current fiat and crypto rates |
| GET | `/api/converter/currencies` | Supported currency list |
| GET | `/api/ml/predict` | Cached proxy to next-hour LSTM prediction |
| GET | `/api/ml/health` | Predictor reachability and model status |
| GET | `/api/ml/model_info` | Predictor metadata |
| GET | `/api/ml/history?limit=50` | Logged predictions with outcome (pending / correct / wrong) |
| GET | `/api/ml/performance` | Live accuracy, baselines, calibration, per-regime (24h/7d/30d/all time) |
| WS | `/ws?streams=...` | Binance combined kline/ticker/depth relay |

`/` returns `{"status":"ok"}` (container health check). Every route except
`/api/auth/config|signup|login|logout` and `/` requires a signed-in
user (httpOnly `ssn_session` JWT cookie; 401 otherwise). `/ws` closes with code
1008 without a valid session. All users see the same data.

Strategy parameter query overrides apply only to rule-based strategy endpoints.
The ML model is BTCUSDT 1h only and has its own features and configuration.

### Model API (port 8001)

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/health` | Model service/load status |
| GET | `/model_info` | Production model metadata and disclaimer |
| GET | `/predict` | BTCUSDT next-hour direction from closed candles |

The predictor emits `UP` or `DOWN`, probabilities, confidence-threshold status,
regime and metadata. It may return `NO_SIGNAL` when neither direction meets
the current threshold. It does not emit a return forecast or target price.

## Current model / strategy separation

- The rule engine uses EMA crossover with RSI/MACD confirmation and ATR-based
  risk levels; backtests and simulated trade management use this strategy.
- The production model is an LSTM using 48 hourly steps and 35 features. It
  serves prediction display only.
- Current recorded validation balanced accuracy is about 52.98%, and the 0.55
  confidence threshold is provisional. The model is research-only, not a
  demonstrated profitable strategy.
- The paper-trade manager stores simulated open/closed trades in PostgreSQL.
  It always uses `strategy.DEFAULT_PARAMS` on 1h (browser strategy settings
  only change that browser's views) and does not send exchange orders.
- `/api/portfolio` turns the bot's trades into a paper account and compares
  them with a backtest of the same candles; `/api/analytics` is the what-if
  backtest. Both use the same accounting (closed trades = TP, SL and expired;
  open trades excluded; equity in exit order).
- The ML evaluator logs each prediction and scores it against the next closed
  candle; it observes the model and never feeds back into the strategy.

## WebSocket message shape

Frontend clients connect to `/ws` on the page's own address (Vite proxies it
in development, Caddy in production), e.g.
`wss://<domain>/ws?streams=kline:btcusdt:1h,ticker:btcusdt,depth:btcusdt:20`.
Relayed frames use `{"stream":"kline|ticker|depth","symbol":"BTCUSDT","data":{...}}`.
The Binance payload is passed through for frontend normalization.

## Persistence

One PostgreSQL database, reached only through the store modules
`services/trade_store.py`, `services/ml_eval_store.py` and
`services/user_store.py` via the pool in `app/db.py`. Tables are created on
backend startup. Schema, connection and the SQLite migration are documented in
[`database.md`](database.md).

## Running it

- **Local:** PostgreSQL running locally and `backend/.env` with
  `DATABASE_URL`; then `start_app.bat`, or run the backend from `backend/`,
  the frontend from `frontend/` and the model service from `ML_Model/api/`.
  The Vite dev server proxies `/api` and `/ws` to port 8000; API docs at
  `http://localhost:8000/docs`.
- **Hosted:** `cp .env.example .env` (DOMAIN, POSTGRES_PASSWORD, JWT_SECRET),
  `docker compose up -d --build`, create accounts with
  `docker compose exec backend python scripts/manage_users.py add ...`.
  Full steps in `DEPLOY.md`.
