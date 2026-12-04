# SS Neural — Backend

FastAPI application for market data, the rule-based strategy, backtests,
the paper-trading bot, login, the portfolio and bot-status APIs, live ML
evaluation, conversion rates and the LSTM service proxy. Persistent data is
stored in PostgreSQL.
The backend runs on port `8000`; TensorFlow inference runs in a separate
service on port `8001`.

## Stack and layout

- Python 3.11+ (the Docker image uses 3.12), FastAPI, uvicorn, httpx,
  websockets, pandas, numpy, Pydantic, psycopg 3 + psycopg-pool (PostgreSQL),
  python-dotenv, PyJWT and argon2-cffi.
- `app/api/`: auth, market, signals, analytics, outcomes, trades, portfolio,
  bot, converter and ML proxy routes.
- `app/services/`: Binance REST access, indicators, strategy + backtests,
  paper-trade manager/store, portfolio, auth + user store, asynchronous ML
  proxy client, ML evaluator and evaluation store.
- `app/db.py`: shared PostgreSQL connection pool used by the store modules.
- `app/ws/`: Binance combined-stream WebSocket relay.
- `scripts/`: `manage_users.py`, `ensure_jwt_secret.py`,
  `migrate_sqlite_to_pg.py`, `find_phantom_trades.py`,
  `find_backfilled_trades.py`.
- `Dockerfile`: production image (non-root, one uvicorn worker, proxy headers).

The ML client calls `ML_API_URL` (default `http://localhost:8001`). The heavy
TensorFlow dependency belongs to `ML_Model/api`, not this application.

## Install and run

1. Make sure PostgreSQL is running and create an app user and database
   (see [Database](#database)).
2. Copy `.env.example` to `.env` and set `DATABASE_URL` (and optionally
   `SIGNUP_CODE`). Set `JWT_SECRET` too, or let `start_app.bat` generate it.
3. Create your account: `python scripts\manage_users.py add you@example.com "Your Name"`.
4. Install and start:

```powershell
cd backend
pip install -e .
python -m uvicorn app.main:app --reload --port 8000
```

On startup the backend connects to PostgreSQL first and stops with a specific
message if it can't (missing `DATABASE_URL`, wrong password, unknown database,
server not running). From the repo root, `start_app.bat` does all of this and
starts the predictor and frontend too.

The app listens on `0.0.0.0:8000`. In development, interactive OpenAPI docs
are at `http://localhost:8000/docs`; with `APP_ENV=production` (set by
docker-compose) `/docs`, `/redoc` and `/openapi.json` are turned off and the
session cookie is `Secure` by default. Hosting: [`../DEPLOY.md`](../DEPLOY.md).

Run the prediction service separately; see
[`../ML_Model/api/README.md`](../ML_Model/api/README.md). The dashboard and
other backend endpoints work when the predictor is offline, but ML prediction
requests report the offline status.

## REST contract

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/auth/config` | `{signupEnabled}` for the login screen (open) |
| POST | `/api/auth/signup` | Create account with invite code, signs in (open) |
| POST | `/api/auth/login` | Check password, set session cookie (open) |
| POST | `/api/auth/logout` | Clear session cookie (open) |
| GET | `/api/auth/me` | Current user |
| POST | `/api/auth/password` | Change own password (needs current one; signs out other sessions, keeps this one) |
| GET | `/api/bot/status` | Paper bot heartbeat: coins, timeframe, default settings, last market check, last error |
| GET | `/api/market/klines?symbol=BTCUSDT&interval=1h&limit=600` | OHLCV candles |
| GET | `/api/market/ticker?symbol=BTCUSDT` | One 24-hour ticker |
| GET | `/api/market/tickers?symbols=BTCUSDT,ETHUSDT` | Multiple tickers |
| GET | `/api/market/depth?symbol=BTCUSDT&limit=20` | Order-book depth |
| GET | `/api/signals?symbol=BTCUSDT&interval=1h&limit=600` | Signals on closed candles, `latest` + `latestStatus` (OPEN/TARGET/STOP/TIMEOUT), snapshot, `lastClosedTime` |
| GET | `/api/analytics?symbols=BTCUSDT,ETHUSDT&interval=1h&limit=600` | Backtest summaries, per-symbol data and trades |
| GET | `/api/outcomes?symbol=BTCUSDT&interval=1h&limit=600` | Rolling-window open/resolved outcomes |
| GET | `/api/trades?symbol=BTCUSDT&limit=500` | Persistent paper-trade history |
| GET | `/api/trades/summary` | Persistent trade counts and win rate |
| GET | `/api/portfolio` | Paper account from the bot's closed trades, per-coin stats, live vs backtest (cached 2 min) |
| GET | `/api/converter/rates` | Fiat and crypto rates + each source's status/age and attribution |
| GET | `/api/converter/currencies` | Supported currency codes |
| GET | `/api/ml/predict?refresh=false` | Cached next-hour BTC/USDT LSTM prediction |
| GET | `/api/ml/health` | Predictor reachability and model load status |
| GET | `/api/ml/model_info` | Loaded model and threshold metadata |
| GET | `/api/ml/history?limit=50` | Logged predictions with outcome |
| GET | `/api/ml/performance` | Live accuracy, baselines, calibration, per-regime (24h/7d/30d/all time) |

Strategy endpoints accept the dashboard's strategy parameters as query
parameters. A failed symbol in `/api/analytics` is returned inline with an
`error` field so that one failed request does not invalidate other symbols.
`/` returns `{"status":"ok"}` (used by the container health check).

## Backtest accounting

`strategy.backtest` marks a signal **OPEN** while fewer than 60 candles have
followed it without TP/SL (R marked to the latest close), **TIMEOUT** after 60
candles (expired: a real closed trade), otherwise TARGET/STOP. `summarize`
uses closed trades only (TP + SL + expired; win = R > 0) and
`equity_from_trades` books them in exit order on $10,000 at 2% risk.
`/api/analytics` adds a combined `portfolio` curve for all symbols.
`/api/portfolio` applies the same functions to the bot's real trades and
compares them with a backtest of the same closed candles
(matched / missed / extra / different outcome). No trading fees yet.

## Converter caching

Currency rates (open.er-api.com: updates once a day, rate limited,
attribution required) are cached 6 h; Binance prices 30 s. On failure the last
good rates are served (`stale`) and retries back off (20 min / 30 s). The two
sources are independent; the response reports each one's `available`,
`updatedAt` (source time), `stale` and `error`, plus `attribution`.

## Paper-trade manager

The FastAPI lifespan starts a background paper-trade manager. Every 60 seconds
it checks BTCUSDT, ETHUSDT, SOLUSDT and BNBUSDT using the default 1-hour
rule-based strategy, opens new signals and resolves tracked trades against
subsequent candles. Ambiguous same-candle stop/target hits are treated as a
stop; unresolved trades time out after 60 bars. It always uses
`strategy.DEFAULT_PARAMS` (the dashboard's strategy settings never reach it).
Trade state is kept in the PostgreSQL `trades` table and exposed by
`/api/trades` and `/api/portfolio`. Each check updates a heartbeat
(`trade_manager.STATUS`: started, last check, ok, last error) served by
`/api/bot/status`. This is simulated tracking, not exchange order execution.

## ML proxy behavior

The backend forwards `/api/ml/predict`, `/api/ml/health` and
`/api/ml/model_info` to the standalone LSTM service. Prediction responses are
cached per UTC hour and concurrent requests are coalesced, avoiding repeated
Binance fetches and model inference for the same candle. A failed prediction
returns a clear HTTP error; health remains available with an `online: false`
response when the predictor cannot be reached.

The model is BTC/USDT 1-hour only and is informational. It is not blended into
the EMA/RSI/MACD strategy or used by the paper-trade manager. Its validation
balanced accuracy is about 53%, and its 55% confidence threshold is provisional.

## Authentication

Accounts control access only — every signed-in user sees the same data.

- Passwords are hashed with Argon2id (`argon2-cffi`); only the hash is stored.
- Login returns a JWT (HS256, signed with `JWT_SECRET`, `SESSION_HOURS`
  lifetime, default 7 days) in the `ssn_session` cookie: httpOnly,
  SameSite=Strict, `Secure` when `COOKIE_SECURE=true`.
- All data routers use `Depends(require_user)`; `/ws` closes with 1008
  without a valid cookie. 401 = not signed in or session ended.
- 5 failed logins for an email within 15 minutes lock it for 15 minutes.
  Unknown emails get the same message and similar response time.
- Sign-up requires `SIGNUP_CODE`; if it's empty, sign-up is disabled.
- `scripts/manage_users.py add|passwd|disable|enable|list` manages accounts.
  Signed-in users can also change their own password on the Settings page.
  `passwd` and `disable` bump the user's `session_version`, signing them out
  everywhere.
- `POST /api/auth/password` (signed in): checks the current password (same
  lockout as login; a wrong one returns 400 so the app doesn't sign the user
  out), requires 10+ characters and a different password, bumps
  `session_version` (other sessions end) and re-issues this browser's cookie.
- The backend refuses to start without a `JWT_SECRET` of at least 32
  characters.

## Closed candles only

Binance's last candle is still forming. `strategy.closed_klines()` drops it
before signals are generated (signals endpoint, analytics, outcomes, paper
bot), so signals never appear and vanish mid-candle. Target/stop checks still
use the forming candle. To check stored paper trades for phantom entries from
before this fix:

```powershell
python scripts\find_phantom_trades.py            # report
python scripts\find_phantom_trades.py --delete   # remove phantom + mismatched
```

The paper bot trades **live signals only**: a trade is opened only if its
signal candle closed within the last 2 candles, so old signals are never
backfilled when the bot starts. To remove trades backfilled before this
change:

```powershell
python scripts\find_backfilled_trades.py            # report
python scripts\find_backfilled_trades.py --delete   # remove them
```

## Live ML evaluation

`services/ml_evaluator.py` runs in the lifespan every 120 seconds: it logs each
new hourly prediction, resolves it once the next hourly candle closes (next
close > predicted candle's close = UP, the model's training target) and trims
the log daily. `/api/ml/performance` and `/api/ml/history` serve the results.
Retention: `ML_LOG_RETENTION_DAYS` (default 90) days of detail, then one
summary row per day kept `ML_SUMMARY_RETENTION_DAYS` (default 730) days.

## Database

PostgreSQL, connection from `DATABASE_URL` (environment or `backend/.env`):

```text
DATABASE_URL=postgresql://<user>:<password>@localhost:5432/<database>
```

```sql
CREATE USER your_app_user WITH PASSWORD 'your_password';
CREATE DATABASE your_database OWNER your_app_user;
```

Tables (created automatically on startup): `trades`, `ml_predictions`,
`ml_daily_summary`, `ml_meta`, `users`. Only the store modules
(`services/trade_store.py`, `services/ml_eval_store.py`,
`services/user_store.py`) contain SQL. Full schema and design notes:
[`../memory-bank/database.md`](../memory-bank/database.md).

To import data from the previous SQLite version, put `trades.db` /
`ml_eval.db` in `backend/data/` and run (safe to re-run; SQLite files are left
untouched):

```powershell
python scripts\migrate_sqlite_to_pg.py
```

## WebSocket contract

Connect to `/ws` on the app's own address (the Vite dev server or Caddy
forwards it), e.g. locally:

```text
ws://localhost:8000/ws?streams=kline:btcusdt:1h,ticker:btcusdt,depth:btcusdt:20
```

The backend relays Binance combined-stream events to clients in the shape
`{"stream":"kline|ticker|depth","symbol":"BTCUSDT","data":{...}}`. The upstream
payload is passed through; reconnect attempts use an increasing backoff.

## Tests

```powershell
cd backend
pytest        # 41 tests
```
