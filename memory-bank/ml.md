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
  -> MLPredictionCard on the ML Insights page (/signals)
```

The predictor fetches Binance candles, discards the currently forming candle,
computes the 35 features, detects the Bull/Bear and Low/High volatility regime,
scales the latest 48 valid consecutive rows, and returns direction
probabilities. The model service reloads its model when the production file
changes.

The backend proxy:

- exposes `/api/ml/predict`, `/api/ml/health` and `/api/ml/model_info`, plus
  `/api/ml/history` and `/api/ml/performance` for the live evaluation;
- caches predictions by UTC hour and coalesces concurrent fetches;
- reports an unavailable predictor through API error details and health state.

The ML Insights page shows the prediction, up/down probabilities, a short
confidence label, the threshold marked **provisional** (with an explanation),
regime, model training time and a research disclaimer. Timing is explicit:
`signal_candle_time` is the open time of the closed candle the model used, so
the card shows **"Predicting HH:MM–HH:MM candle"** (open + 1h to open + 2h,
local time), the close it is compared with and **"Result in N min"**. If no
new prediction arrives within 3 minutes after the predicted candle closes, an
**out-of-date** banner appears and the card dims (a failed refresh before that
shows a one-line notice). The UI polls the backend every minute; the
prediction stays cached until the next UTC hour unless
`/api/ml/predict?refresh=true` is requested.

## Live evaluation (predictions vs reality)

A backend background job, `backend/app/services/ml_evaluator.py`, runs every
120 seconds:

1. **Log** — fetch the current prediction (through the hourly cache) and store
   it in PostgreSQL `ml_predictions` if its candle is new (`PENDING`).
2. **Resolve** — once the next hourly candle has closed (candle time + 2h),
   fetch it from Binance: `actual = UP` if next close > predicted candle's
   close, else `DOWN` (the training target; ties = DOWN). Mark `RESOLVED` with
   `correct`; candles older than Binance returns become `EXPIRED`.
3. **Trim** — daily: rows older than `ML_LOG_RETENTION_DAYS` (90) are folded
   into one `ml_daily_summary` row per UTC day (counts only) and deleted;
   summaries older than `ML_SUMMARY_RETENTION_DAYS` (730) are deleted.

`/api/ml/performance` reports, for 24h / 7d / 30d / all time: accuracy with
standard error, balanced accuracy, majority and always-UP baselines,
signals-only accuracy and coverage, Brier score, calibration (5% P(up)
buckets) and per-regime accuracy. `/api/ml/history` returns recent predictions
with their outcome. The **ML Live Performance** card (ML Insights page) shows
these. It opens on **All time**; the 24h and 7-day tabs say they can never
hold enough predictions to judge the model, and 30 days / All time warn below
500 resolved predictions (~3 weeks). Accuracy is coloured green/red only when
it differs from the baseline by more than 2 standard errors ("not clearly
different" otherwise); "Signals only" shows its own ± margin; the history
lists each prediction by its **predicted** candle. Predictions are only logged
while the backend and predictor run (hosting keeps them running).

**Open question (parked):** an LSTM-specific confidence threshold
("Stage 13c"). Agreed first step: a threshold table from this live log
(coverage and hit rate ± error per threshold; ~400 signals are needed to tell
55% from a coin flip).
Storage details: [`database.md`](database.md).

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

`start_app.bat` (repo root) starts the predictor, backend and frontend
together locally. Hosted, the `predictor` container runs it (Python 3.12,
`tensorflow-cpu==2.22.0`, `keras==3.15.1`, `scikit-learn==1.8.0`, pinned in
`ML_Model/api/requirements.txt` to the versions the model and scaler were
saved with; verified to load and predict). `models/` and `data/` are mounted
read-only. The monthly retrain is the `retrain` service, run by cron:
`docker compose run --rm retrain && docker compose restart predictor`
(it runs as the server user so files stay owned by them; see `DEPLOY.md`).
To run the model service on its own locally, from `ML_Model\api`:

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
