
# SS Neural — AI Trading Dashboard

SS Neural is a paper-first crypto trading dashboard with a React frontend, a
Python API, a rule-based strategy and a separate research LSTM prediction
service. It uses public market-data APIs; it does not place live orders.

## Architecture

```text
frontend/                 React 19 + Vite dashboard
  src/routes/             Home, Signals, Analytics, Converter, Portfolio, Settings
  src/components/         Dashboard cards, charts, LSTM prediction card
  src/lib/                REST/WebSocket clients, types, settings store
backend/                  FastAPI app on port 8000
  app/api/                 Market, signals, analytics, outcomes, trades,
                           converter and ML proxy endpoints
  app/services/            Binance client, indicators, strategy,
                           persistent paper-trade manager and ML client
ML_Model/api/              Standalone LSTM service and rolling retraining pipeline
memory-bank/               Project and model documentation
```

The browser talks only to the backend. The backend proxies ML requests to the
separate TensorFlow service (default `http://localhost:8001`). The service
separation keeps TensorFlow and model loading out of the main API process.

## What is implemented

- Live Binance market data, charts, signals, backtests and performance analytics.
- Rule-based EMA/RSI/MACD signals with ATR-sized stops and targets. Strategy
  settings are editable from the dashboard.
- Background paper-trade monitoring for BTCUSDT, ETHUSDT, SOLUSDT and BNBUSDT.
  Trades and their outcomes are stored in SQLite and exposed through `/api/trades`.
- A BTC/USDT 1-hour LSTM direction prediction on the Signals page. The card
  displays up/down probabilities, confidence-threshold status, market regime,
  candle/model timestamps and the research disclaimer.
- A fiat/crypto converter with live fiat rates and Binance crypto prices.
- Binance WebSocket relay for live chart, ticker and depth streams.

The LSTM predicts direction only. It is not blended into rule-based signals,
does not drive the paper-trade manager, and does not place orders. Its latest
recorded validation balanced accuracy is about 53%; the 55% confidence threshold
is provisional and transaction costs can exceed the measured edge. Treat its
output as experimental research, not financial advice or a profitable strategy.

## Run locally

Start each service in its own terminal. Use a Python environment that has the
dependencies for that service installed.

### Backend (port 8000)

```powershell
cd backend
pip install -e .
uvicorn app.main:app --reload --port 8000
```

### LSTM predictor (port 8001)

```powershell
cd ML_Model\api
pip install fastapi uvicorn tensorflow scikit-learn joblib pandas numpy requests
uvicorn api.predictor:app --host 127.0.0.1 --port 8001
```

The production model files must exist under
`ML_Model\api\models\production\`. Bootstrap/retrain instructions are in
[`ML_Model/api/README.md`](ML_Model/api/README.md). Override the backend's
predictor URL with `ML_API_URL` if the model service is hosted elsewhere.

### Frontend (port 5173)

```powershell
cd frontend
npm install
npm run dev
```

Vite proxies `/api` and `/ws` to the backend. Open `http://localhost:5173`.

If the LSTM service is stopped or its model is unavailable, the rest of the
dashboard remains usable; the prediction card reports why its prediction could
not be loaded. The backend exposes `/api/docs` for the HTTP API documentation.

## Key API routes

| Route | Purpose |
| --- | --- |
| `/api/market/*` | Binance candles, tickers and order-book depth |
| `/api/signals`, `/api/analytics`, `/api/outcomes` | Rule-based signals, backtests and rolling-window outcomes |
| `/api/trades`, `/api/trades/summary` | Persistent paper-trade history and counts |
| `/api/converter/rates`, `/api/converter/currencies` | Fiat/crypto rates and supported currencies |
| `/api/ml/predict`, `/api/ml/health`, `/api/ml/model_info` | LSTM service proxy |
| `/ws` | Binance combined-stream relay |

See the [backend README](backend/README.md) for request/response details and
the [memory bank](memory-bank/) for system design and current project status.

