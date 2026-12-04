# Tech Context — SS Neural

> Runtime services, dependencies, API boundaries and visual-system constraints.

## Runtime

- **Frontend:** React 19, Vite, TypeScript, TanStack Router, Tailwind CSS v4,
  Recharts, lightweight-charts, lucide-react and sonner.
- **Backend:** Python 3.11+, FastAPI, uvicorn, httpx, websockets, pandas, numpy,
  Pydantic v2, psycopg 3 + psycopg-pool (PostgreSQL), python-dotenv, PyJWT and
  argon2-cffi (login).
- **Database:** PostgreSQL 16: a local Windows install on `localhost:5432`
  for development; the `db` container (postgres:16-alpine) when hosted. See
  [`database.md`](database.md).
- **ML service:** separate FastAPI process with TensorFlow/Keras, scikit-learn,
  joblib, pandas, numpy and requests. Docker pins `tensorflow-cpu==2.22.0`,
  `keras==3.15.1`, `scikit-learn==1.8.0` (the versions the production model
  and scaler were saved with) on Python 3.12 (`ML_Model/api/requirements.txt`).
- **Hosting:** Docker Compose: Caddy 2 (HTTPS, static frontend, reverse proxy),
  python:3.12-slim images for backend and predictor, node:22 for the frontend
  build. See `../DEPLOY.md`.
- **Market data:** public Binance REST and WebSocket APIs.
- **Converter:** open.er-api.com for FX and Binance USDT-quoted spot prices.

## Services and configuration

| Service | Default address | Responsibility |
| --- | --- | --- |
| Vite frontend | `http://localhost:5173` | Dashboard; proxies `/api` and `/ws` |
| FastAPI backend | `http://localhost:8000` | Market, strategy, paper trades, converter, ML proxy |
| LSTM predictor | `http://localhost:8001` | BTCUSDT hourly model inference |
| PostgreSQL | `localhost:5432` | Paper trades, users and ML prediction log |

Hosted (Docker Compose), only `web` is public:

| Container | Port | Responsibility |
| --- | --- | --- |
| `web` (Caddy) | 80, 443 (public) | HTTPS, built frontend, `/api` + `/ws` → backend |
| `backend` | 8000 (internal) | Same as above, `APP_ENV=production`, one worker |
| `predictor` | 8001 (internal) | LSTM inference; model/data mounted read-only |
| `db` | 5432 (internal) | PostgreSQL, volume `pgdata` |
| `backup` | none | Daily `pg_dump` → `./backups` (14 days) |
| `retrain` | none | Monthly retrain (cron), profile `tools` |

Backend settings (environment variables, or `backend/.env` loaded by
python-dotenv; template `backend/.env.example`):

| Variable | Default | Purpose |
| --- | --- | --- |
| `DATABASE_URL` | none (required) | `postgresql://<user>:<password>@localhost:5432/<database>` |
| `ML_API_URL` | `http://localhost:8001` | Model-service address |
| `ML_LOG_RETENTION_DAYS` | `90` | Detailed ML prediction rows kept |
| `ML_SUMMARY_RETENTION_DAYS` | `730` | Per-day ML summaries kept |
| `JWT_SECRET` | none (required, ≥32 chars) | Signs login cookies; `start_app.bat` generates it; changing it signs everyone out |
| `SIGNUP_CODE` | empty (sign-up disabled) | Invite code for the sign-up form |
| `SESSION_HOURS` | `168` | Login lifetime |
| `COOKIE_SECURE` | `false` (`true` in production) | Cookie sent over HTTPS only |
| `APP_ENV` | `development` | `production` turns off `/docs`, `/redoc`, `/openapi.json` and defaults `COOKIE_SECURE` to true |

Docker Compose reads its own root `.env` (template `.env.example`): `DOMAIN`,
`POSTGRES_USER/PASSWORD/DB`, `JWT_SECRET`, `SIGNUP_CODE`, optional
`HOST_UID/HOST_GID`, `BACKUP_KEEP_DAYS`, `SESSION_HOURS`; it builds
`DATABASE_URL` and `ML_API_URL` for the backend itself.

The frontend does not call port 8001 directly.

One-click start on Windows: `start_app.bat` (repo root). It finds the venv
(`VENV_DIR`, active venv, `AI_Trading_Bot\.venv`, the parent folder's
`.venv`, then `backend\.venv`), uses the venv's `python.exe -m ...` (so a
moved venv still works), picks a Python with TensorFlow for the predictor
(`ML_PYTHON` overrides), checks packages, model files and the PostgreSQL
connection, then opens three service windows. `stop_app.bat` stops whatever
listens on ports 8001, 8000 and 5173.

Run focused checks from the relevant directories:

```powershell
# Backend (41 tests)
cd backend
pytest

# Frontend
cd frontend
npx tsc --noEmit
npx vite build
```

TensorFlow/model dependencies are intentionally not part of the backend's
`pyproject.toml`; install and run them in the model service's environment.
Installation, bootstrap and inference commands are in
[`../ML_Model/api/README.md`](../ML_Model/api/README.md).

## Code layout

```text
frontend/src/components/       Dashboard components, MLPredictionCard, MLPerformanceCard
frontend/src/lib/              API/WebSocket clients, types, settings store
frontend/src/routes/            Home, ML Insights (/signals), Analytics (backtest), Converter,
                                Portfolio (real paper-bot results), Settings
backend/app/api/                FastAPI routes, including /api/ml, /api/trades and /api/portfolio
backend/app/services/           Strategy, Binance, trade manager/store, ML proxy,
                                ML evaluator + evaluation store
backend/app/db.py               Shared PostgreSQL connection pool
backend/scripts/                manage_users, ensure_jwt_secret, migrate_sqlite_to_pg,
                                find_phantom_trades, find_backfilled_trades
backend/app/services/portfolio.py  Paper account + live-vs-backtest comparison
backend/app/api/bot.py          Paper bot status (heartbeat)
frontend/src/lib/prefs.ts       Per-browser preferences (trade pop-ups)
docker-compose.yml, deploy/     Production stack (Caddy HTTPS, backend, predictor,
                                PostgreSQL, backups, retrain); see DEPLOY.md
*/Dockerfile                    backend, ML_Model/api, frontend (build -> Caddy)
frontend/src/lib/auth.tsx       Sign-in state, global 401 handling
frontend/src/components/LoginPage.tsx  Login / invite sign-up screen and AuthGate
ML_Model/api/api/predictor.py   Standalone LSTM prediction API
ML_Model/api/src/               Feature, training and rolling retraining scripts
memory-bank/                    Project documentation
```

## API/model constraints

- The backend is the browser-facing API; Vite proxies `/api` and `/ws` in
  development, Caddy in production (same address; the cookie is SameSite=Strict).
- The LSTM uses 48 consecutive closed hourly candles and 35 features, and only
  covers BTCUSDT/1h.
- Model inference is informational; it is not coupled to strategy parameters,
  the EMA/RSI/MACD signal engine, paper-trade management or order execution.
- Model API failures must be surfaced in health/error UI. Do not silently use
  a fake prediction.
- Paper trades are simulation records stored by the backend, not exchange
  orders.
- Only the store modules (`trade_store.py`, `ml_eval_store.py`,
  `user_store.py`) contain SQL; everything else
  calls their functions.

## Fixed palette and typography

The palette is defined in `frontend/src/styles.css`; preserve the established
dark background, slate cards, gold accents, green profit and red loss tokens.
Do not reintroduce OKLCH approximations over the explicit brand values.

- Display: Space Grotesk
- Body: Inter
- Numeric/monospaced data: JetBrains Mono
