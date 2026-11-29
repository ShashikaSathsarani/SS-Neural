# ML Model — SS Neural

> Current production inference and research context. The standalone LSTM
> predictor is integrated into the dashboard, but it does not drive trading.

## Production model

The deployed model is a binary LSTM classifier for BTCUSDT's next 1-hour
direction. It predicts from closed candles and returns `UP` or `DOWN`; a
confidence filter can change the displayed signal to `NO_SIGNAL`. It does not
predict a target price and has no `STEADY` class.

| Property | Current implementation |
| --- | --- |
| Model | TensorFlow/Keras LSTM |
| Input sequence | 48 consecutive closed hourly candles |
| Features | 35 engineered market, trend, momentum, volatility, volume and candle features |
| Symbol/timeframe | BTCUSDT / 1h only |
| Production artifacts | `ML_Model/api/models/production/lstm_current.keras`, `lstm_current_scaler.pkl`, `model_metadata.json` |
| Recorded validation | 52.98% balanced accuracy in current model metadata |
| Confidence threshold | 0.55, provisional for this LSTM |
| Data window | Five years of hourly candles (43,800 hours) |

The feature set includes hourly returns (1/3/6/12/24h), RSI, normalized MACD
components, distances from SMA/EMA 10/20/50/200, EMA50/EMA200 spread, realized
volatility (6/24/72h), normalized ATR, Bollinger width/position, relative
volume, volume change, relative trade count, taker-buy measures, average trade
size, and candle body/range/wick/close-location measures. See
`ML_Model/api/api/predictor.py` and `src/14_rolling_retrain.py` for the
authoritative feature order.

The production artifact metadata currently records training on
2026-11-28 UTC, a window from 2021-11-04 to 2026-10-25, a 48-step sequence,
and a volatility regime threshold around 0.00597. Metadata changes after a
successful retrain; check `models/production/model_metadata.json` for the
active artifact's values.

## Inference and dashboard flow

```text
Closed Binance 1h candles
  -> ML_Model/api/api/predictor.py (port 8001)
  -> backend /api/ml/* proxy (port 8000)
  -> MLPredictionCard on /signals
```

The predictor fetches Binance candles, discards the currently forming candle,
computes the 35 features, detects the Bull/Bear and Low/High volatility regime,
scales the latest 48 valid consecutive rows, and returns direction
probabilities. The model service reloads its model when the production file
changes.

The backend proxy:

- exposes `/api/ml/predict`, `/api/ml/health` and `/api/ml/model_info`;
- caches predictions by UTC hour and coalesces concurrent fetches;
- reports an unavailable predictor through API error details and health state.

The Signals page shows the prediction, up/down probabilities, threshold status,
regime, candle timestamp, model training time and a research disclaimer. The UI
polls the backend; the prediction remains cached until the next UTC hour unless
the backend `/api/ml/predict?refresh=true` route is requested.

## Important separation and limitations

- The existing EMA/RSI/MACD strategy remains deterministic and rule-based.
- The LSTM output is informational only: it is not blended into strategy
  confidence, signals, the paper-trade manager, or execution.
- The dashboard's background paper-trade manager uses the rule-based strategy
  only. There is no live order placement.
- Around 53% validation balanced accuracy is modest and does not establish a
  profitable edge. The current 0.55 cutoff is provisional; fees can exceed
  the model's measured edge. Do not present this as financial advice.
- Missing model files, Binance errors, feature gaps or non-consecutive hourly
  candles can prevent a prediction. The UI should surface those failures
  instead of showing invented values.

## Data, training and deployment

`ML_Model/api/src/14_rolling_retrain.py` maintains hourly candle and feature
files in `data/live/`, retrains on a chronological window and writes an audit
log. The production candidate is gated against the current model's validation
balanced accuracy unless `--force` is deliberately used. Keep the saved scaler,
model and metadata together when deploying.

Run the model service from `ML_Model\api`:

```powershell
uvicorn api.predictor:app --host 127.0.0.1 --port 8001
```

Run a scheduled retrain from the same directory with:

```powershell
python src\14_rolling_retrain.py
```

The backend defaults to `ML_API_URL=http://localhost:8001`. Detailed bootstrap,
API and dependency instructions live in `ML_Model/api/README.md`.

## Research track (not the deployed model)

The package also retains Logistic Regression and XGBoost training scripts,
feature-selection results and research outputs. Older plans describing a
dual-XGBoost classifier/regressor, 15-feature data set, three direction classes
or next-hour return/price target are not the current production integration.
Do not describe those as active dashboard behavior unless a later implementation
actually wires and validates them.
