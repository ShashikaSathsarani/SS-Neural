# Strategy, Analytics and AI Prediction — SS Neural

## 1. Rule-based trading strategy

The backend's active trading strategy is a deterministic trend-following
system. It is intentionally separate from the dashboard's experimental LSTM
prediction.

**Implementation:** `backend/app/services/strategy.py`

- Indicators: EMA(12/26), RSI(14), MACD(12/26/9) and ATR(14).
- BUY: fast EMA crosses above slow EMA, RSI is in `[50, rsiUpper]`, and MACD
  histogram is positive.
- SELL: fast EMA crosses below slow EMA, RSI is in `[rsiLower, 50]`, and MACD
  histogram is negative.
- Entry: signal candle close.
- Stop: entry +/- `atrStopMult * ATR` (default 1.5 ATR).
- Target: stop distance multiplied by `rrRatio` (default 2:1 R:R).
- Signal confidence blends trend, momentum, volume and MACD direction
  coherence; signals below `minConfidence` (default 55) are filtered.

The Settings page changes rule-based parameters and those values are sent to
the backend on strategy endpoints.

## 2. Backtests and outcome reporting

The backtester walks candles after each signal to determine target, stop,
timeout or open status. If stop and target both appear touched in one candle,
it assumes stop first (conservative ordering). Resolved TARGET/STOP results
drive realized equity; open trades are not represented as realized exits.

`/api/analytics` provides aggregate and per-symbol performance, confidence
calibration, R-multiple distribution and trade details. `/api/outcomes`
recomputes state against the requested rolling candle window.

The separate background paper-trade manager monitors BTCUSDT, ETHUSDT, SOLUSDT
and BNBUSDT using the default 1h strategy. It stores simulated trade history
in SQLite and resolves stops/targets/timeouts over time; `/api/trades` returns
this persistent history. Neither backtesting nor the paper manager submits
real exchange orders.

## 3. LSTM direction model

An independent TensorFlow/Keras model is integrated for research display:

- **Task:** binary direction classification for the next BTCUSDT 1h candle.
- **Inputs:** 48 consecutive closed candles represented by 35 features.
- **Outputs:** `prob_up`, `prob_down`, raw `UP`/`DOWN`, and `NO_SIGNAL` when
  confidence is below the current threshold.
- **Regime context:** Bull/Bear using EMA50/EMA200 spread and Low/High
  volatility using a 24h volatility threshold.
- **Current validation:** about 52.98% balanced accuracy in production model
  metadata. The 0.55 confidence threshold remains provisional for the LSTM.

The predictor lives in `ML_Model/api/api/predictor.py` and runs separately
(default port 8001). Backend routes `/api/ml/predict`, `/api/ml/health` and
`/api/ml/model_info` proxy the service. The `/signals` page presents the
prediction, confidence, regime, timestamps and disclaimer.

The serving path discards Binance's still-forming candle, checks the latest
48-hour sequence for gaps/invalid features and loads the matching scaler and
model artifacts. `14_rolling_retrain.py` maintains the rolling data and uses a
chronological validation gate before replacing the production model, unless
explicitly forced.

### Hard boundary

The LSTM prediction is not used by rule-based `analyze()`, backtests, trade
entry/management or live execution. It does not predict a numeric target price
or a `STEADY` class. Older XGBoost/return-regression plans are research history,
not the current deployed behavior.

### Model limitations

Balanced accuracy near 53% is modest and does not establish a profitable edge.
Transaction costs may exceed the measured edge; the 0.55 filter is provisional.
Show the model's research disclaimer and report offline/model errors rather
than substituting fabricated values. Do not frame output as financial advice.

## 4. Important files

| File | Purpose |
| --- | --- |
| `backend/app/services/indicators.py` | EMA, RSI, ATR, MACD and supporting math |
| `backend/app/services/strategy.py` | Rule-based signals, backtests and summaries |
| `backend/app/services/trade_manager.py` | Background simulated trade monitoring |
| `backend/app/services/trade_store.py` | Persistent SQLite paper-trade records |
| `backend/app/services/ml.py` | Backend HTTP proxy and hourly prediction cache |
| `backend/app/api/ml.py` | Backend ML endpoints |
| `ML_Model/api/api/predictor.py` | Model loading, features, regimes and inference |
| `ML_Model/api/src/14_rolling_retrain.py` | Rolling data and production retraining |
| `frontend/src/components/MLPredictionCard.tsx` | Prediction display and error states |
| `frontend/src/routes/signals.tsx` | Signals page with ML card |
