# SS Neural — AI Trading Bot

Low-risk, ML-ready AI trading dashboard with a separated **React/TypeScript
frontend** and **Python/FastAPI backend**. The backend owns the strategy
engine, market-data fetching, and (eventually) ML models. The frontend is
a thin SPA that renders candles, signals, backtests, and toasts.

```
D:\PROJECTS\AI Trading Bot\
├── frontend/            # React 19 + Vite SPA (TanStack Router in memory mode)
│   ├── package.json
│   ├── vite.config.ts   # proxies /api + /ws -> http://localhost:8000 in dev
│   ├── index.html
│   └── src/
│       ├── components/  # Sidebar, TopNav, CandlestickChart, cards, Logo
│       ├── hooks/       # use-mobile (UI only)
│       ├── lib/         # api.ts (REST + WS hooks), params-store, types, utils
│       └── routes/      # index, signals, analytics, portfolio, settings
│
├── backend/             # FastAPI + pandas/numpy — strategy engine lives here
│   ├── pyproject.toml
│   └── app/
│       ├── main.py      # FastAPI app, CORS, router registration, lifespan
│       ├── config.py
│       ├── api/         # market, signals, analytics, outcomes (REST)
│       ├── services/    # binance.py (httpx+WS), indicators.py, strategy.py, ml.py
│       ├── models/      # Pydantic v2 schemas
│       └── ws/          # WebSocket relay for Binance streams
│
├── memory-bank/         # project context files (projectbrief, techContext, etc.)
├── bot-strat-central/   # legacy Lovable/SSR app — kept as backup, safe to delete later
└── README.md
```

## Strategy (current — rule-based, low risk)

- **Indicators**: EMA(12), EMA(26), RSI(14), ATR(14), MACD(12/26/9).
- **BUY**: EMA fast crosses ABOVE slow, RSI in [50, rsiUpper], MACD histogram > 0.
- **SELL**: EMA fast crosses BELOW slow, RSI in [rsiLower, 50], MACD histogram < 0.
- **Risk**: stop = entry ± 1.5 × ATR · target = entry ± 3.0 × ATR (2:1 R:R) · 2% risk per trade.
- **Confidence**: blend of EMA-slope trend, RSI momentum, volume conviction, MACD coherence.
- **ML**: `backend/app/services/ml.py` is an empty plug — a real sklearn/torch
  model can drop in there later without touching the frontend contract.

## Run it locally

### 1. Backend (http://localhost:8000)

**Windows PowerShell** (you already have `.venv` created):
```powershell
cd backend
.venv\Scripts\Activate.ps1          # activate the venv (run once per terminal)
pip install -e .                     # install fastapi, uvicorn, pandas, numpy, httpx, websockets, scikit-learn
uvicorn app.main:app --reload --port 8000
```

If `Activate.ps1` is blocked by execution policy, run it with:
```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.venv\Scripts\Activate.ps1
```
…or skip activation and call uvicorn directly via the venv exe:
```powershell
.venv\Scripts\uvicorn.exe app.main:app --reload --port 8000
```

**Unix / macOS**:
```bash
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -e .
uvicorn app.main:app --reload --port 8000
```

Health check: open `http://localhost:8000/api/docs` for the OpenAPI UI.

### 2. Frontend (http://localhost:5173)
```bash
cd frontend
npm install
npm run dev
```
The Vite dev server proxies `/api/*` and `/ws` to the backend, so the SPA
calls relative URLs in dev.

### 3. Verify
- Dashboard loads live Binance candles + signal card + order book.
- /signals shows real per-symbol signal history.
- /analytics shows aggregated win rate, profit factor, R-multiple histogram,
  confidence calibration, and the trade ledger (all from the backend).
- Update a Strategy Parameter in /settings — every dashboard widget
  re-evaluates immediately (params are sent as query params to the backend).

## Real-time

The backend owns the Binance WebSocket connection(s); the frontend opens a
single WebSocket to `/ws?streams=...` and the backend relays upstream
Binance events. REST endpoints are polled on 10–60 s intervals today; the
WebSocket layer is in place for chart/ticker/depth streaming once we wire
the chart to it.

## Notes
- The bot runs in **paper / prediction mode**. Live order placement is not
  implemented — Settings has placeholder inputs for Binance API keys.
- `bot-strat-central/` (the old TanStack Start SSR app) is kept untouched
  as a backup; delete it once the new split has equal or better parity.