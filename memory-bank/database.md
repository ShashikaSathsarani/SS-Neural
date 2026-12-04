# Database — SS Neural

> PostgreSQL schema, connection setup and storage boundaries. Canonical
> reference for anything the backend persists. Migrated from SQLite on
> 2026-12-01.

## Role in the architecture

The database is the app's **memory**: it stores only what cannot be fetched
again or recomputed.

| Data | Where it lives | Why |
| --- | --- | --- |
| Paper trades opened/closed by the bot | PostgreSQL `trades` | Events over time; can't be re-fetched from Binance |
| ML predictions and their outcomes | PostgreSQL `ml_*` tables | A past prediction can't be recreated after retraining |
| Candles, tickers, order book | Not stored (live Binance) | Binance is the source of truth |
| Rule-based signals and backtests (incl. Analytics page) | Not stored (recomputed per request) | Cheap and deterministic |
| Trained LSTM model | Files in `ML_Model/api/models/production/` | Large binaries, written by retraining |
| User accounts (login only) | PostgreSQL `users` | Who may use the app; all users see the same data |
| Login session | httpOnly cookie in the browser (JWT) | Stateless; verified on every request |
| Dashboard strategy parameters | Browser `localStorage` | Per-browser preference; the bot uses `DEFAULT_PARAMS` (shared DB settings planned) |
| Trade pop-up on/off | Browser `localStorage` (`ssneural.prefs.v1`) | Per-browser preference |

## Connection

- **Server:** PostgreSQL 16 in two setups:
  - **Local development:** installed on the developer's Windows machine
    (postgresql.org installer, Windows service) on `localhost:5432`.
  - **Hosted (since 2026-12-02):** the `db` container in `docker-compose.yml`
    (postgres:16-alpine, data in the `pgdata` Docker volume, health check;
    not published to the internet). Compose builds the backend's
    `DATABASE_URL` from `POSTGRES_USER/PASSWORD/DB` in the root `.env`
    (password letters and digits only, since it goes inside the URL).
- **Setting:** `DATABASE_URL` in `backend/.env` (gitignored; template in
  `backend/.env.example`), loaded by `python-dotenv` in `app/config.py`.
  Real environment variables override the file.

  ```text
  DATABASE_URL=postgresql://<user>:<password>@localhost:5432/<database>
  ```

  URL-encode special characters in the password (`@` → `%40`, `#` → `%23`,
  `:` → `%3A`, `/` → `%2F`, `%` → `%25`).
- **Accounts:** use a dedicated app user that owns the app database; keep the
  `postgres` admin account for setup and pgAdmin only.

  ```sql
  CREATE USER your_app_user WITH PASSWORD 'your_password';
  CREATE DATABASE your_database OWNER your_app_user;
  ```

- **Tables are created automatically** on backend startup
  (`trade_store.init_db()` via the trade manager, `ml_eval_store.init_db()`
  via the ML evaluator) with `CREATE TABLE IF NOT EXISTS`.
- **Inspecting data:** pgAdmin → `localhost:5432` → *your_database → Schemas
  → public → Tables*, or `psql -h localhost -U your_app_user -d your_database`
  then `\dt`.
- **Backups:** locally `pg_dump` (or pgAdmin Backup/Restore). Hosted, the
  `backup` container runs `deploy/backup.sh`: `pg_dump --no-owner
  --no-privileges | gzip` to `./backups/<db>_<UTC time>.sql.gz` every 24 h,
  keeping `BACKUP_KEEP_DAYS` (14). Copy them off the server. Restore (tested:
  identical row counts): stop the backend, then
  `gunzip -c backups/<file>.sql.gz | docker compose exec -T db psql -U ssneural -d ssneural`.
  Never `docker compose down -v` (deletes the volume).

## Code structure

```text
backend/app/db.py                     Shared psycopg 3 ConnectionPool (1-5 conns, dict rows)
backend/app/services/trade_store.py   trades table (only module that touches it)
backend/app/services/ml_eval_store.py ml_predictions / ml_daily_summary / ml_meta
backend/app/services/user_store.py    users (accounts for login only)
backend/scripts/migrate_sqlite_to_pg.py  One-off copy of old SQLite data
```

- `with connection() as conn:` borrows a connection and runs **one
  transaction**: commit at the end of the block, rollback on exception.
- Rows are dicts (`row["symbol"]`), matching the old `sqlite3.Row` access.
- The pool is opened in `main.py`'s lifespan **before** the background jobs
  start and closed on shutdown; scripts/tests open it lazily and it closes at
  interpreter exit (`atexit`).
- `open_pool()` makes one direct test connection first, so failures report the
  real reason (password authentication failed / database does not exist /
  server not running) instead of a generic pool timeout.
- Only the store modules contain SQL. API routes, background jobs and the
  frontend call store functions and never see the database.
- `start_app.bat` step `[4/6]` checks that `backend\.env` exists and PostgreSQL
  is reachable before starting the backend. It does not start PostgreSQL.

## Schema

All prices and timestamps use `DOUBLE PRECISION` — PostgreSQL's `REAL` keeps
only ~6 significant digits and would silently round BTC prices. Times are unix
seconds (UTC).

### `trades` — simulated trades from the paper-trade manager (kept forever)

| Column | Type | Notes |
| --- | --- | --- |
| `id` | `BIGINT GENERATED BY DEFAULT AS IDENTITY` | Primary key |
| `symbol` | `TEXT NOT NULL` | e.g. `BTCUSDT` |
| `direction` | `TEXT NOT NULL` | `BUY` / `SELL` |
| `entry_price`, `stop`, `target` | `DOUBLE PRECISION NOT NULL` | Trade plan |
| `confidence` | `DOUBLE PRECISION NOT NULL` | Strategy confidence |
| `atr`, `rsi`, `ema_fast`, `ema_slow` | `DOUBLE PRECISION` | Indicators at entry |
| `entry_time` | `DOUBLE PRECISION NOT NULL` | Signal candle time |
| `status` | `TEXT NOT NULL DEFAULT 'OPEN'` | `OPEN` → `TARGET` / `STOP` / `TIMEOUT` |
| `exit_price`, `exit_time` | `DOUBLE PRECISION` | Set on close |
| `r_multiple`, `pnl_pct` | `DOUBLE PRECISION` | Result |
| `interval` | `TEXT DEFAULT '1h'` | Timeframe |
| `created_at`, `updated_at` | `DOUBLE PRECISION NOT NULL` | Row timestamps |

Indexes: `status`, `symbol`, **unique** `(symbol, entry_time)` (deduplicates
signals). `open_trade()` uses `INSERT ... ON CONFLICT DO NOTHING RETURNING id`;
`close_trade()` uses `SELECT ... FOR UPDATE` so two closes can't interleave.
A skipped duplicate still consumes an identity value, so ids can have gaps
(normal in PostgreSQL; ids are not shown in the UI).

### `users` — accounts for login (added 2026-12-01)

Accounts only control access. There is no `user_id` on any other table: every
signed-in user sees the same trades and ML data.

| Column | Type | Notes |
| --- | --- | --- |
| `id` | `BIGINT GENERATED BY DEFAULT AS IDENTITY` | Primary key |
| `email` | `TEXT NOT NULL UNIQUE` | Stored lower-case; login name |
| `display_name` | `TEXT NOT NULL` | Shown in the top bar |
| `password_hash` | `TEXT NOT NULL` | Argon2id hash — never the password |
| `is_active` | `BOOLEAN NOT NULL DEFAULT TRUE` | `false` = cannot sign in |
| `session_version` | `INTEGER NOT NULL DEFAULT 0` | Copied into each login token; bumped on password reset, own password change or disable, which invalidates existing sessions (a self-service change re-issues the current browser's cookie) |
| `created_at` | `TIMESTAMPTZ NOT NULL DEFAULT now()` | |
| `last_login_at` | `TIMESTAMPTZ` | Updated on each successful login |

Created at backend startup (`user_store.init_db()` in `main.py`) and by
`scripts/manage_users.py`. Manage accounts with
`python scripts\manage_users.py add|passwd|disable|enable|list` (password typed
at a hidden prompt; hosted: `docker compose exec backend python
scripts/manage_users.py ...`). Signed-in users can change their own password
on the Settings page (`POST /api/auth/password`).

### `ml_predictions` — one row per hourly LSTM prediction (kept 90 days)

| Column | Type | Notes |
| --- | --- | --- |
| `candle_time` | `BIGINT` | Primary key: open time of the closed candle used |
| `close_price` | `DOUBLE PRECISION NOT NULL` | That candle's close |
| `prob_up` | `DOUBLE PRECISION NOT NULL` | Model P(up) |
| `prediction` | `TEXT NOT NULL` | `UP` / `DOWN` (raw 0.5 cut-off) |
| `signal` | `TEXT NOT NULL` | `UP` / `DOWN` / `NO_SIGNAL` |
| `regime` | `TEXT` | e.g. `Bull_LowVol` |
| `conf_threshold` | `DOUBLE PRECISION` | Threshold the predictor used |
| `model_trained_on` | `TEXT` | Model version |
| `logged_at` | `DOUBLE PRECISION NOT NULL` | When logged |
| `status` | `TEXT NOT NULL DEFAULT 'PENDING'` | `PENDING` / `RESOLVED` / `EXPIRED` |
| `next_close` | `DOUBLE PRECISION` | Next candle's close |
| `actual` | `TEXT` | Real direction `UP` / `DOWN` |
| `correct` | `BOOLEAN` | Raw prediction vs actual |
| `resolved_at` | `DOUBLE PRECISION` | When checked |

Index: `status`.

### `ml_daily_summary` — trimmed days kept as counts (kept 730 days)

| Column | Type | Notes |
| --- | --- | --- |
| `day` | `TEXT` | Primary key, `YYYY-MM-DD` (UTC, by candle time) |
| `n` | `INTEGER NOT NULL` | Predictions that day |
| `agg_json` | `JSONB NOT NULL` | Confusion matrix, signal counts, Brier sum, calibration buckets, per-regime hits |

### `ml_meta` — small evaluator state

| Column | Type | Notes |
| --- | --- | --- |
| `key` | `TEXT` | Primary key: `logging_since`, `last_trim` |
| `value` | `JSONB NOT NULL` | Value |

The ML tables are prefixed `ml_` because they now share one database with
`trades`. Retention is configurable with `ML_LOG_RETENTION_DAYS` (default 90)
and `ML_SUMMARY_RETENTION_DAYS` (default 730). Trimming runs in one
transaction; freed space is reclaimed by PostgreSQL's autovacuum.

## SQLite → PostgreSQL migration (2026-12-01)

- **Before:** `backend/data/trades.db` and `backend/data/ml_eval.db` (embedded
  SQLite, WAL mode, `threading.Lock` per store).
- **Code changes:** `?` → `%s`; `REAL` → `DOUBLE PRECISION`;
  `INTEGER PRIMARY KEY AUTOINCREMENT` → identity column;
  `last_insert_rowid()` → `RETURNING id`; `INSERT OR IGNORE` /
  `sqlite3.IntegrityError` → `ON CONFLICT ... DO NOTHING`; JSON text → `JSONB`;
  0/1 → `BOOLEAN`; `.fetchone()[0]` → named column; WAL pragmas, `VACUUM` and
  the Python locks removed; tables renamed `predictions` / `daily_summary` /
  `meta` → `ml_predictions` / `ml_daily_summary` / `ml_meta`.
- **Unchanged:** store function signatures and return values, so no API,
  background-job or frontend changes.
- **Verification** (against a real PostgreSQL 16 with password auth): the
  trade store returned identical results to the SQLite version; ML metrics,
  trimming and the evaluator loop matched; the migration script reproduced
  identical trades, prediction history and performance for every window, and
  is safe to re-run.
- **Data:** the working copy had no `backend/data/` folder at migration time
  (fresh clone; the folder is gitignored), so PostgreSQL started empty. To
  import old data later, place the `.db` files in `backend/data/` and run
  `python scripts\migrate_sqlite_to_pg.py` from `backend/` (keeps trade ids,
  resets the identity counter, prints a row-count comparison, leaves the
  SQLite files untouched).

## Future changes

- Replace `CREATE TABLE IF NOT EXISTS` in `init_db()` with **Alembic**
  migrations once the schema starts changing.
- ~~Run PostgreSQL as a `db` service in docker-compose~~ done 2026-12-02.
- Planned table(s) for shared strategy settings: one row of params (JSONB,
  updated_at, updated_by) + a history table; trades gain a JSONB column with
  the settings they were opened with (see `progress.md` > Deferred backlog).
- In the cloud, point `DATABASE_URL` at a managed database (e.g. AWS RDS);
  restrict network access to the backend and keep the password in a secrets
  manager.
- Store calls are synchronous inside the async backend; fine at current load.
  Wrap them in `asyncio.to_thread` (or move to an async driver) if queries
  become heavy.
