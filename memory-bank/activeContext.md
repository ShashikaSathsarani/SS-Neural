# Active Context — SS Neural

> Current system state and the next useful work. Update after meaningful
> implementation changes. Last full review: 2026-12-02.

## Current architecture

- `frontend/`: React 19 + Vite dashboard. Pages: **Home** (`/`), **ML Insights**
  (`/signals`), **Analytics** (`/analytics`, strategy backtest), **Converter**
  (`/converter`), **Portfolio** (`/portfolio`, the paper bot's real results) and
  **Settings** (`/settings`). Every page requires sign-in.
- `backend/`: FastAPI on port 8000: Binance market data, the rule-based
  strategy, backtests, the background paper-trading bot, login, the portfolio
  and bot-status APIs, the converter and the ML proxy + live ML evaluation.
- `ML_Model/api/`: standalone TensorFlow/Keras LSTM service (port 8001),
  BTCUSDT 1h only. TensorFlow stays out of the backend.
- PostgreSQL: tables `trades`, `users`, `ml_predictions`, `ml_daily_summary`,
  `ml_meta`. See [`database.md`](database.md).
- **Two ways to run** (see [`split-architecture.md`](split-architecture.md)):
  - **Local (Windows, development):** `start_app.bat` / `stop_app.bat`; local
    PostgreSQL; Vite dev server proxies `/api` and `/ws`.
  - **Hosted (Docker, production):** `docker-compose.yml` with Caddy (HTTPS +
    built frontend), backend (`APP_ENV=production`), predictor, PostgreSQL
    container and a daily backup job; step-by-step in `../DEPLOY.md`.
    Not deployed to a server yet.
- `memory-bank/`: canonical project documentation.

## What each page does now

| Page | Contents (all data real unless noted) |
| --- | --- |
| Home | Welcome card; BTC/ETH/SOL price cards (sparklines are decorative); price chart 1m–1d with signal markers and TP/SL lines; **Signal Engine** (1h, closed candles, status/age/current R, last 5 signals with TP/SL/Expired/Open chips); **Trade Outcomes** (the bot's record for the selected coin, open positions with live R, "View all" → Portfolio); **Order Book** (live, relative size bars, headings, spread in $ and %, "No updates" warning); **Performance Summary** (1h backtest of the selected coin). |
| ML Insights | **ML Prediction** (next BTC 1h candle: "Predicting HH:MM–HH:MM candle", vs close, result countdown, out-of-date banner, threshold marked provisional); **ML Live Performance** (opens on All time; accuracy ± error coloured only when clearly above/below baseline; signals-only ± error; calibration; per regime; last 24 predictions by predicted candle). The Signal History card is hidden (code kept in `components/SignalHistoryCard.tsx`). |
| Analytics | Backtest of BTC, ETH, SOL, BNB, XRP over the last 600 closed candles (15m/1h/4h/1d). Statistics use closed trades (TP + SL + expired); open trades are listed, not counted; one combined equity curve in exit order; win rate coloured against break-even 1/(1+R:R). No fees yet. |
| Converter | 9 cryptos × 16 fiat currencies. Backend caches currency rates 6 h (source updates daily) and Binance prices 30 s, keeps last good rates on failure, sources independent; page shows each source's age, the required ExchangeRate-API credit link, readable tiny values. |
| Portfolio | The paper bot's real results: $10,000 paper account (2% risk per trade), 8 stat tiles, equity curve, Market Watch, per-coin table, **Live vs backtest** (matched / missed / extra / different outcome since the first trade, ≤ ~41 days), full trade history with coin/result filters and live R on open trades. |
| Settings | **Account** (who is signed in, change own password); **Strategy Settings** (per browser only: defaults shown, changes highlighted, validated, applied on blur/Enter); **Paper bot** (read-only: health line from the bot's heartbeat, coins, timeframe, rules, open positions) + a real "Trade pop-ups" switch. |

## Paper-trading bot (backend `services/trade_manager.py`)

- Every 60 s checks BTCUSDT, ETHUSDT, SOLUSDT, BNBUSDT on **1h** with
  `strategy.DEFAULT_PARAMS` (never the browser's settings).
- Signals from **closed candles only**; opens a trade only for a **live**
  signal (candle closed within the last 2 candles), never backfills.
- Exits on TP/SL touches (forming candle included; same-candle tie = stop) or
  expiry after 60 candles. Stored in PostgreSQL `trades`. No real orders.
- Heartbeat `trade_manager.STATUS` (started, last check, last error) →
  `/api/bot/status` → Settings page.

## AI model status

Binary LSTM direction classifier, BTCUSDT 1h: 48 closed hourly steps × 35
features → P(up), `UP`/`DOWN`/`NO_SIGNAL`. Validation balanced accuracy about
52.98%; the 0.55 threshold is provisional (taken from the LR/XGB research).
Display only: it never affects signals, backtests or the bot. Live evaluation
logs every prediction and scores it against the next closed candle. See
[`ml.md`](ml.md).

## Summary of the 2026-12-01 / 12-02 work

Full detail per change is in [`progress.md`](progress.md).

1. **Storage and access:** SQLite → PostgreSQL (one pool, store modules only);
   login for 2–3 personal accounts (Argon2id, JWT httpOnly cookie, lockout,
   invite-code sign-up off by default, `manage_users.py`).
2. **Correct signals and bot:** closed-candle signals everywhere (no
   repainting / phantom trades); live-only paper trading (no backfill);
   cleanup scripts `find_phantom_trades.py` and `find_backfilled_trades.py`.
3. **Page-by-page review with the user** (every page): Signal Engine status and
   results; Trade Outcomes rework; Order Book fixes; Strategies card removed;
   ML Prediction and ML Live Performance clarity fixes; Signal History hidden;
   "Signals" renamed **ML Insights**; Analytics backtest accounting fixed
   (open vs expired, combined equity, break-even colours); Converter caching
   and fallbacks; Portfolio rebuilt as the bot's real results with live vs
   backtest; Settings rebuilt (fake API-key and toggle cards removed; account,
   validated strategy settings, bot status).
4. **Hosting:** Docker stack (Caddy HTTPS, backend, predictor, PostgreSQL,
   backups, monthly retrain), production mode (`APP_ENV=production`: API docs
   off, Secure cookies), `DEPLOY.md`. A Home-page crash during Binance outages
   was found by the production test and fixed (`lib/ws.ts`).
5. **Decisions recorded for later:** shared, changeable strategy settings in
   the database (design in `progress.md` > Deferred backlog); LSTM threshold
   study; Analytics fees + longer history; Order Book roadmap.

Tests: 41 backend tests pass (`pytest`); frontend `tsc --noEmit` clean and
`vite build` succeeds.

## Known limitations

- **Strategy settings are per browser**; the bot always uses the defaults (the
  Settings page says so). Shared server-side settings are planned.
- Analytics has **no trading fees** yet and only 600 candles (about 25 days on
  1h); the Portfolio comparison covers at most ~41 days.
- The LSTM threshold (0.55) is provisional; live ML accuracy needs about 500
  resolved predictions (~3 weeks) before it means much. Predictions and bot
  trades are only recorded while the app runs (hosting keeps it running).
- Placeholders still on screen: top-bar search, bell, "Updated Xs ago" and
  "Backend Connected"; the price cards' sparklines. Not yet reviewed with the
  user: Welcome card and Home Performance Summary.
- Order Book prices always use 2 decimals and the stream sends 10 updates/s
  (roadmap: tick-size decimals, 1 update/s to save bandwidth).
- Login lockout counters live in memory (reset on restart); no email-based
  password reset (owner uses `manage_users.py passwd`; signed-in users can
  change their own password).
- Docker images have not been built on a real server yet (this sandbox cannot
  reach Docker Hub); everything else in the stack was tested. Binance blocks
  US IP addresses, so the server must be outside the US.
- Schema changes still use `CREATE TABLE IF NOT EXISTS` (no Alembic).

## Suggested next steps

1. Restart locally, click through every page, commit and push (remove the
   tracked `ML_Model/api/api/__pycache__/predictor.cpython-313.pyc` with
   `git rm --cached`).
2. Deploy with `DEPLOY.md` (server outside the US, 2 vCPU / 4 GB, domain).
3. Let the hosted bot and ML evaluation collect data; then compare live vs
   backtest (Portfolio) and live ML accuracy vs research.
4. Then, in the user's order of choice: shared strategy settings with
   "Test these settings"; Analytics fees + longer history; ML threshold table;
   Order Book roadmap; GitHub Actions CI/CD; Alembic migrations.
