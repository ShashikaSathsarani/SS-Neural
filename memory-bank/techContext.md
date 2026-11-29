# Tech Context — SS Neural

> Runtime services, dependencies, API boundaries and visual-system constraints.

## Runtime

- **Frontend:** React 19, Vite, TypeScript, TanStack Router, Tailwind CSS v4,
  Recharts, lightweight-charts, lucide-react and sonner.
- **Backend:** Python 3.11+, FastAPI, uvicorn, httpx, websockets, pandas, numpy
  and Pydantic v2.
- **ML service:** separate FastAPI process with TensorFlow/Keras, scikit-learn,
  joblib, pandas, numpy and requests.
- **Market data:** public Binance REST and WebSocket APIs.
- **Converter:** open.er-api.com for FX and Binance USDT-quoted spot prices.

## Services and configuration

| Service | Default address | Responsibility |
| --- | --- | --- |
| Vite frontend | `http://localhost:5173` | Dashboard; proxies `/api` and `/ws` |
| FastAPI backend | `http://localhost:8000` | Market, strategy, paper trades, converter, ML proxy |
| LSTM predictor | `http://localhost:8001` | BTCUSDT hourly model inference |

Set `ML_API_URL` in the backend process to change the model-service address.
The frontend does not call port 8001 directly.

Run focused checks from the relevant directories:

```powershell
# Backend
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
frontend/src/components/       Dashboard components and MLPredictionCard
frontend/src/lib/              API/WebSocket clients, types, settings store
frontend/src/routes/            Home, Signals, Analytics, Converter, Portfolio, Settings
backend/app/api/                FastAPI routes, including /api/ml and /api/trades
backend/app/services/           Strategy, Binance, trade manager/store, ML proxy
ML_Model/api/api/predictor.py   Standalone LSTM prediction API
ML_Model/api/src/               Feature, training and rolling retraining scripts
memory-bank/                    Project documentation
```

## API/model constraints

- The backend is the browser-facing API; Vite proxies `/api` and `/ws` in
  development.
- The LSTM uses 48 consecutive closed hourly candles and 35 features, and only
  covers BTCUSDT/1h.
- Model inference is informational; it is not coupled to strategy parameters,
  the EMA/RSI/MACD signal engine, paper-trade management or order execution.
- Model API failures must be surfaced in health/error UI. Do not silently use
  a fake prediction.
- Paper trades are simulation records stored by the backend, not exchange
  orders.

## Fixed palette and typography

The palette is defined in `frontend/src/styles.css`; preserve the established
dark background, slate cards, gold accents, green profit and red loss tokens.
Do not reintroduce OKLCH approximations over the explicit brand values.

- Display: Space Grotesk
- Body: Inter
- Numeric/monospaced data: JetBrains Mono
