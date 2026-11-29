# Active Context — SS Neural

> Current system state and the next useful work. Update after meaningful
> implementation changes.

## Current architecture

- `frontend/`: React 19 + Vite dashboard with Home, Signals, Analytics,
  Converter, Portfolio and Settings routes.
- `backend/`: FastAPI app on port 8000, owning market-data access, the
  rule-based strategy, analytics, persistent paper trades and the ML proxy.
- `ML_Model/api/`: standalone TensorFlow/Keras LSTM FastAPI service, normally
  on port 8001. TensorFlow stays out of the main backend environment.
- `memory-bank/`: canonical project documentation.

## Current functionality

- Binance market data via REST and the backend WebSocket relay. Chart, ticker
  and depth hooks use the relay for live updates; analytics/outcomes continue
  to use polling.
- EMA/RSI/MACD rule-based signals with ATR risk levels, configurable strategy
  parameters, backtests and performance analytics.
- Background paper-trade manager monitors BTCUSDT, ETHUSDT, SOLUSDT and
  BNBUSDT on 1h candles. SQLite retains trade history for `/api/trades`.
- `/signals` includes a BTCUSDT 1h LSTM prediction card. The standalone
  predictor is proxied through `/api/ml/*`, and predictions are cached per UTC
  hour by the backend.
- `/converter` converts between supported fiat currencies and crypto using
  external FX rates and Binance spot prices.
- No live order placement. The LSTM does not influence the rule-based strategy
  or paper-trade manager.

## AI model status

The current production integration is a binary LSTM direction classifier,
not the earlier proposed dual XGBoost direction/return model. It uses 48 closed
hourly steps with 35 features, outputs up/down probabilities and a
confidence-filtered `UP`/`DOWN`/`NO_SIGNAL`, and is limited to BTCUSDT 1h.
Current model metadata records about 52.98% validation balanced accuracy; the
0.55 confidence threshold is provisional. The prediction is research-only,
not a validated trading edge.

Start the backend and LSTM service separately. The backend defaults to
`ML_API_URL=http://localhost:8001`; production model, scaler and metadata must
be present under `ML_Model/api/models/production/`. See
[`ml.md`](ml.md) and [`../ML_Model/api/README.md`](../ML_Model/api/README.md).

## Recent documentation update — 2026-11-29

- Updated project-owned Markdown to reflect the integrated LSTM prediction
  path, model limitations, persistent paper trades and converter.
- Removed stale claims that the ML service is only a placeholder or that
  dual-XGBoost regression is the deployed model.

## Known limitations

- The LSTM service requires separate TensorFlow dependencies and model files;
  prediction requests fail visibly when it is offline or not bootstrapped.
- Model output is informational only; it is not included in strategy,
  backtesting, paper trading or execution decisions.
- Paper-trade monitoring uses fixed default symbols, timeframe and strategy
  parameters; it is not live exchange trading.
- Converter rates depend on public external FX and Binance endpoints.
- Analytics and outcomes still poll because they recompute from candle
  windows; the live market stream is reserved for chart/price/depth updates.
- Some dashboard summary widgets remain illustrative rather than fully
  derived from multiple independently-configured strategies.

## Suggested next steps

1. Add focused integration tests for ML proxy cache/health behavior and the
   persistent trade endpoints.
2. Record out-of-sample, fee-aware evaluation for the LSTM before considering
   any decision-making use.
3. Keep the frontend/backend API and operational docs synchronized as new
   routes or model behavior are added.
