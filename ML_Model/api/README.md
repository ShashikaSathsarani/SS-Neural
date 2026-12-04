# BTC/USDT LSTM Prediction Service

This package serves the current research LSTM used by SS Neural's ML Insights
page (`/signals`). It predicts the direction of the next BTC/USDT 1-hour candle from
completed Binance candles. It is a standalone FastAPI process because
TensorFlow is intentionally kept out of the main dashboard backend.

## Current model

- **Model:** binary LSTM direction classifier.
- **Input:** a 48-hour sequence of 35 engineered features, scaled using the
  scaler saved with the production model.
- **Output:** `P(UP)` and `P(DOWN)`, raw direction (`UP`/`DOWN`), and a
  confidence-filtered signal (`UP`/`DOWN`/`NO_SIGNAL`).
- **Scope:** BTCUSDT, hourly candles only.
- **Data safety:** the service drops Binance's newest still-forming candle;
  prediction features use only closed candles. It rejects a sequence with
  missing/non-consecutive hourly data.
- **Regime context:** Bull/Bear is based on EMA50/EMA200 spread and High/Low
  volatility is based on the saved 75th-percentile 24-hour volatility threshold.
- **Refresh:** `14_rolling_retrain.py` updates the rolling dataset and can
  replace the production model when its chronological validation balanced
  accuracy is no worse than the current model. The serving process detects
  a changed model file and reloads it.

The current checked-in model metadata records a validation balanced accuracy
of approximately 52.98%, 48 input hours, a five-year rolling window, and a
training timestamp of 2026-11-28 UTC. The serving confidence threshold is
currently a provisional 0.55; it is not an LSTM-optimized trading threshold.
Research performance is not evidence of profitability. Transaction costs can
exceed the measured edge; do not treat predictions as trading advice.

The LSTM does **not** predict a price target or a `STEADY` class, does not alter
the EMA/RSI/MACD rule-based strategy, and does not place or manage orders.
Older LR/XGBoost training scripts and results are research references; the
deployed inference path loads `models/production/lstm_current.keras`.

## Package layout

```text
api/predictor.py                 Prediction, health and model-info endpoints
src/04_engineer_features.py      Feature-engineering reference
src/05_detect_regimes.py         Regime-detection reference
src/08_train_models.py           Logistic Regression research trainer
src/08_train_xgboost.py          XGBoost research trainer
src/13_train_lstm.py             LSTM research trainer
src/14_rolling_retrain.py        Production rolling-data/retraining pipeline
data/processed/                  Bootstrap candles and model inputs
data/live/                       Rolling candles, features, volatility threshold
models/production/               Active model, scaler and metadata
models/archive/                  Previous production models
logs/                            Retraining audit log
requirements.txt                 Pinned packages for the Docker image
Dockerfile                       Predictor / retrain image (Python 3.12, CPU)
```

## Install and bootstrap

Run the following from the `ML_Model\api` directory in an environment with
Python 3.11+:

```powershell
pip install fastapi uvicorn tensorflow scikit-learn joblib pandas numpy requests
python src\14_rolling_retrain.py --bootstrap
```

Bootstrap creates or seeds the rolling hourly candle store, computes features
and trains the first production model. The model service requires all three
production files:

```text
models/production/lstm_current.keras
models/production/lstm_current_scaler.pkl
models/production/model_metadata.json
```

If these model artifacts already exist, do not bootstrap just to start the API.
Monthly refresh can be scheduled with Windows Task Scheduler or another
scheduler:

```powershell
python src\14_rolling_retrain.py
```

Review the retraining log and validation gate before relying on any updated
model. `--dry-run` processes data without swapping the model; `--force` bypasses
the validation gate and should be used only deliberately.

## Run the prediction API

Start it in its own terminal from `ML_Model\api`:

```powershell
uvicorn api.predictor:app --host 127.0.0.1 --port 8001
```

The SS Neural backend defaults to `ML_API_URL=http://localhost:8001`; set this
environment variable before starting the backend to use another address.
For local use, keep the predictor bound to loopback rather than exposing it
publicly.

Test the service with:

```powershell
curl.exe http://localhost:8001/health
curl.exe http://localhost:8001/model_info
curl.exe http://localhost:8001/predict
```

### Service endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/health` | Service and model-loaded status |
| GET | `/model_info` | Model metadata, feature count, sequence length and disclaimer |
| GET | `/predict` | Next-hour direction from the most recent closed candle |

## Dashboard integration

`start_app.bat` in the repo root starts this service together with the backend
and frontend. The frontend does not call port 8001 directly. It calls the backend's
`/api/ml/predict`, `/api/ml/health` and `/api/ml/model_info` routes. The backend
caches predictions per UTC hour, coalesces concurrent requests and exposes an
offline explanation when the predictor is unavailable. The ML Insights page
renders the prediction, both probabilities, the (provisional) threshold, the
candle being predicted and when its result is known, current regime, model
training time and disclaimer, and warns when the prediction is out of date.

The backend also evaluates the model live: it logs every prediction in
PostgreSQL, checks it against the next closed candle and reports accuracy,
balanced accuracy, the naive baseline, calibration and per-regime results via
`/api/ml/performance` (ML Live Performance card). See
[`../../memory-bank/ml.md`](../../memory-bank/ml.md).

## Docker (hosted)

In the production stack (`../../docker-compose.yml`, guide `../../DEPLOY.md`)
this package runs as two services built from `Dockerfile`:

- `predictor`: `uvicorn api.predictor:app --port 8001`, reachable only by the
  backend. `models/` and `data/` are mounted **read-only** from the server.
- `retrain`: `python src/14_rolling_retrain.py`, run monthly by cron as the
  server user: `docker compose run --rm retrain && docker compose restart predictor`.

`requirements.txt` pins `tensorflow-cpu==2.22.0`, `keras==3.15.1` and
`scikit-learn==1.8.0`: the production model was saved with Keras 3.15.1 and
the scaler with scikit-learn 1.8.0 (verified: the model loads and predicts on
Linux with these versions, no scaler version warning). Update the pins
together with the model if you retrain with newer libraries.

## Prediction response

```json
{
  "signal_candle_time": "2026-11-28T07:00:00+00:00",
  "close_price": 97432.5,
  "regime": "Bull_LowVol",
  "prob_up": 0.5872,
  "prob_down": 0.4128,
  "prediction": "UP",
  "signal": "UP",
  "confidence_label": "MODERATE (55–60%) — above threshold",
  "above_threshold": true,
  "confidence_threshold": 0.55,
  "vol_threshold": 0.00597,
  "model_trained_on": "2026-11-28T11:24:30+00:00",
  "model_window_start": "2021-11-04",
  "model_window_end": "2026-10-25",
  "server_time_utc": "2026-11-28T08:00:00+00:00",
  "disclaimer": "Research model — not a profitable trading signal."
}
```
