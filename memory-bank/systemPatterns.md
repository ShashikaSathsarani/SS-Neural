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
- **No exchange execution:** paper trade records are simulated and no private
  Binance endpoints are used for orders.

## Data flows

```text
Binance REST / WebSocket -> backend -> frontend market hooks and chart
Binance candles -> backend strategy -> signals/backtests -> dashboard
Background paper manager -> SQLite trade store -> /api/trades -> dashboard
Binance closed 1h candles -> LSTM API -> backend /api/ml/* -> Signals card
FX API + Binance prices -> backend converter API -> Converter route
```

The browser never needs a direct connection to port 8001. Model output is
isolated from the strategy and paper-trading flows.

## Key patterns

### 1. Backend-owned strategy and market data

Python services own signal generation, indicators and backtests. Frontend
strategy parameters are persisted in the browser and passed to the strategy
endpoints; the ML predictor uses its separately versioned feature/model setup.

### 2. ML proxy and hourly prediction cache

`backend/app/services/ml.py` is an HTTP client, not the model itself. It calls
the standalone model API, caches predictions by UTC hour, coalesces concurrent
requests and surfaces service errors. The model service drops the still-forming
Binance candle and rejects feature windows with gaps or invalid values.

### 3. Paper trade persistence differs from backtest outcomes

`/api/outcomes` recomputes trades over a bounded candle window. The
background paper-trade manager instead records open/closed simulated trades in
SQLite, so old history does not disappear when candles scroll out of the
backtest window. Neither flow submits real orders.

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

### 6. Single strategy-parameter store

The frontend's `params-store.ts` is the dashboard source for configurable
rule-based strategy parameters. The backend applies query overrides for the
strategy endpoints. The LSTM uses its own fixed sequence/features and is not
silently coupled to those controls.

## UI and code conventions

- Route modules live in `frontend/src/routes/`; API and shared types live in
  `frontend/src/lib/`.
- Backend API routes live in `backend/app/api/`; reusable business logic lives
  under `backend/app/services/`.
- Model inference and retraining files live under `ML_Model/api/`.
- Keep API JSON field names aligned with `frontend/src/lib/types.ts`.
- Keep the dashboard's fixed palette and existing component patterns.
