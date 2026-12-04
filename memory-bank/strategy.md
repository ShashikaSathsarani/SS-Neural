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
- **Closed candles only** (since 2026-12-01): `strategy.closed_klines()`
  drops Binance's still-forming last candle before `analyze()` in every caller
  (`/api/signals`, `/api/analytics`, `/api/outcomes`, the paper-trade
  manager). Before this, a cross could appear mid-candle and vanish by the
  close ("repainting"), and the paper bot could save such phantom trades.
- Entry: signal candle close. Signals carry `time` (signal candle open time,
  used for chart markers and trade dedupe) and `closeTime` (= entry time).
- Stop: entry +/- `atrStopMult * ATR` (default 1.5 ATR).
- Target: stop distance multiplied by `rrRatio` (default 2:1 R:R).
- Signal confidence blends trend, momentum, volume and MACD direction
  coherence; signals below `minConfidence` (default 55) are filtered.

The Settings page changes rule-based parameters **for that browser only**:
the values are kept in localStorage and sent to the backend with each
strategy request (chart markers, Signal Engine, Analytics). **The paper bot
always trades with `DEFAULT_PARAMS`**; the page says so and flags values that
differ. Planned (postponed by the user, 2026-12-02): one shared, server-side
settings set used by the bot and every page, with history and a "Test these
settings" backtest before saving; see `progress.md` > Deferred backlog.

## 2. Backtests and outcome reporting

The backtester (`strategy.backtest`) walks candles after each signal to
determine its result. If stop and target both appear touched in one candle, it
assumes stop first (conservative ordering). Results (since 2026-12-01):

- **TARGET / STOP:** TP or SL touched (exit at that level).
- **TIMEOUT (expired):** neither within 60 candles; exit at the 60th candle's
  close. A real closed trade.
- **OPEN:** fewer than 60 candles after the signal and no TP/SL yet (the data
  ran out). R is marked to the latest close; not a final result.

`summarize` computes every statistic from **closed** trades (TP + SL +
expired): win rate = closed trades with R > 0 ÷ closed (`winRateAll` = TP hit
rate), expectancy = average R per closed trade, profit factor, best/worst,
streaks (in exit order), R distribution and confidence bands. Open trades are
listed but never counted. `equity_from_trades` books closed trades in **exit**
order (trades overlap) on a $10,000 account risking 2% per trade
(P&L = equity × 2% × R). There are no trading fees yet (planned: 0.1% per
side). Win rates are judged against break-even 1/(1+R:R) (33% at 2:1).

Exits (target/stop touches) may use the forming candle: a real touch during
the current hour counts. `strategy.signal_status()` applies the same rules to
the latest signal for `/api/signals` (`latestStatus`: OPEN / TARGET / STOP /
TIMEOUT, bars elapsed of 60, exit, last price); the Signal Engine card shows
it with the signal's age and current R. Each of the 5 `recent` signals carries
the same `status`, shown as a result chip (TP / SL / Expired / Open with R).

`/api/analytics` (Analytics page) provides aggregate and per-symbol
performance (TP / SL / expired / open counts), one combined equity curve for
all symbols (`portfolio`), confidence calibration, R-multiple distribution and
the trade ledger, over the last 600 closed candles (about 25 days on 1h).
`/api/outcomes` recomputes state against the requested rolling candle window.

The separate background paper-trade manager monitors BTCUSDT, ETHUSDT, SOLUSDT
and BNBUSDT using the default 1h strategy. **Live trading only** (since
2026-12-01): it opens a trade only when the signal candle closed within
`LIVE_WINDOW_CANDLES` (2) candles (`trade_manager.is_live_signal`), so it never
backfills older signals with hindsight — the record is genuine forward paper
trading. The app is meant to run continuously (cloud hosting); signals that
fire while it is down are not traded. It stores simulated trade history
in PostgreSQL (`trades` table) and resolves stops/targets/timeouts over time; `/api/trades` returns
this persistent history. Neither backtesting nor the paper manager submits
real exchange orders. `scripts/find_phantom_trades.py` re-checks stored trades
against closed-candle signals (valid / phantom / mismatched / too old) and
`--delete` removes phantom and mismatched ones. `scripts/find_backfilled_trades.py`
finds trades saved more than the live window after their entry (backfilled
before the live-only change) and `--delete` removes them.

The Home page **Trade Outcomes** card shows this bot record for the selected
coin: Open / Wins / Losses / Expired counts over all closed trades, total R and
win rate (wins ÷ (wins + losses)), open positions with TP, SL, live R and
candles elapsed, and the last 8 closed trades (TP / SL / Expired with R, entry
→ exit). Pop-ups for new and closed bot trades (all coins) come from the same
`/api/trades` data; the card no longer polls `/api/outcomes`. Its "View all"
link opens the Portfolio page.

The **Portfolio** page (`/api/portfolio`, `services/portfolio.py`) is the
bot's full record: a $10,000 paper account built from its closed trades with
the same accounting as the backtest, per-coin statistics, the trade history,
and **live vs backtest**: the bot's trades next to a backtest of the same
closed 1h candles and default settings since its first trade (up to ~41 days;
100 candles of indicator warm-up). Trades are matched on the signal candle
time: *matched*, *missed* (the backtest traded, the bot did not, e.g. it was
offline), *extra* (the bot traded, the backtest did not) and *different
outcome*.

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
`/api/ml/model_info` proxy the service. The ML Insights page (`/signals`)
presents the prediction, which candle it predicts, confidence, regime and
disclaimer.

A backend evaluator logs every hourly prediction and scores it against the
next closed candle; `/api/ml/performance` and the ML Live Performance card show
live accuracy, balanced accuracy, the naive baseline, calibration and
per-regime results. This observes the model only — it does not change
strategy behaviour. See [`ml.md`](ml.md).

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
| `backend/app/services/strategy.py` | Rule-based signals, backtests, summaries, `equity_from_trades` |
| `backend/app/services/portfolio.py` | Paper account and live-vs-backtest comparison |
| `backend/app/api/portfolio.py` | `/api/portfolio` (comparison cached 2 min) |
| `backend/app/services/trade_manager.py` | Background simulated trade monitoring |
| `backend/app/services/trade_store.py` | Persistent paper-trade records (PostgreSQL `trades`) |
| `backend/app/db.py` | Shared PostgreSQL connection pool |
| `backend/app/services/ml.py` | Backend HTTP proxy and hourly prediction cache |
| `backend/app/api/ml.py` | Backend ML endpoints (predict, health, model_info, history, performance) |
| `backend/app/services/ml_evaluator.py` | Logs, resolves and trims ML predictions |
| `backend/app/services/ml_eval_store.py` | ML evaluation storage and metrics (PostgreSQL `ml_*`) |
| `ML_Model/api/api/predictor.py` | Model loading, features, regimes and inference |
| `ML_Model/api/src/14_rolling_retrain.py` | Rolling data and production retraining |
| `frontend/src/components/MLPredictionCard.tsx` | Prediction display and error states |
| `frontend/src/components/MLPerformanceCard.tsx` | Live accuracy, calibration and recent predictions |
| `frontend/src/routes/signals.tsx` | ML Insights page (ML prediction and performance cards) |
| `frontend/src/routes/analytics.tsx` | Strategy backtest page |
| `frontend/src/routes/portfolio.tsx` | The bot's real results and live vs backtest |
