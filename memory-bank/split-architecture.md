# Architecture — SS Neural

## Runtime services

```text
Browser (Vite: 5173)
   | REST + WebSocket
   v
FastAPI backend (8000) ---- Binance public REST / WebSocket
   |
   | ML_API_URL (default http://localhost:8001)
   v
LSTM prediction API (8001) ---- Binance public REST
```

The browser uses the backend as its API boundary. The separate TensorFlow
process avoids adding a large ML runtime to the ordinary backend. Start the
backend and model API independently; the backend's other routes remain
available when the model service is offline.

## Repository layout

```text
frontend/                 React 19 + Vite dashboard
  src/components/         Cards, charts, navigation, MLPredictionCard
  src/lib/                REST/WebSocket clients, shared types, param store
  src/routes/             Home, Signals, Analytics, Converter, Portfolio, Settings
backend/                  FastAPI app and service layer
  app/api/                 HTTP routes
  app/services/            Binance, indicators, strategy, paper trade, ML proxy
  app/ws/                  Binance WebSocket relay
ML_Model/api/              Standalone LSTM service and retraining workflow
memory-bank/               Project documentation
```

## API contract

### Backend (port 8000)

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/market/klines`, `/ticker`, `/tickers`, `/depth` | Binance market data |
| GET | `/api/signals` | Rule-based signals, latest signal and snapshot |
| GET | `/api/analytics` | Backtest summaries, per-symbol reports and trade ledger |
| GET | `/api/outcomes` | Rolling-window open/resolved outcomes |
| GET | `/api/trades` | Persistent paper-trade history from SQLite |
| GET | `/api/trades/summary` | Persistent trade counts and win rate |
| GET | `/api/converter/rates` | Current fiat and crypto rates |
| GET | `/api/converter/currencies` | Supported currency list |
| GET | `/api/ml/predict` | Cached proxy to next-hour LSTM prediction |
| GET | `/api/ml/health` | Predictor reachability and model status |
| GET | `/api/ml/model_info` | Predictor metadata |
| WS | `/ws?streams=...` | Binance combined kline/ticker/depth relay |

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
- The paper-trade manager stores simulated open/closed trades in SQLite. It
  does not send exchange orders.

## WebSocket message shape

Frontend clients connect to
`ws://localhost:8000/ws?streams=kline:btcusdt:1h,ticker:btcusdt,depth:btcusdt:20`.
Relayed frames use `{"stream":"kline|ticker|depth","symbol":"BTCUSDT","data":{...}}`.
The Binance payload is passed through for frontend normalization.

## Local development

Run the backend from `backend/`, the frontend from `frontend/`, and (if using
the prediction card) the model service from `ML_Model/api/`. The Vite dev
server proxies `/api` and `/ws` to port 8000. Detailed commands live in the
root, backend and model-service READMEs.
