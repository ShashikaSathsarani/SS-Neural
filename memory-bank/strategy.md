# SS Neural — Strategy, Indicators & ML Integration Guide

> A complete technical reference for the strategy engine, the four
> indicators it uses, and the step-by-step plan to add machine learning
> on top. Written so you understand exactly what's running and how to
> upgrade it later.

---

## 1. Strategy Overview

SS Neural runs a **deterministic rule-based trend-following strategy**
with explicit volatility-based risk management. It is intentionally
simple and conservative — designed to be understandable, testable, and
safe before any ML is added.

**Engine location:** `backend/app/services/strategy.py`
**Rules:** EMA crossover + RSI confirmation + MACD momentum filter
**Risk:** ATR-sized stops with fixed 2:1 reward-to-risk
**Output:** Fully specified trades — Entry, Take Profit, Stop Loss, and
a Confidence score (0–100) for every signal.

---

## 2. Indicators Used

The engine uses exactly four classic technical indicators, all computed
from raw OHLCV candle data (open, high, low, close, volume).

### EMA — Exponential Moving Average (fast 12, slow 26)

- **What it measures:** The average price over a rolling window, with
  more weight on recent prices (exponential weighting).
- **Why 12 and 26:** These are the most widely-used values (standard
  MACD defaults). The fast EMA follows price closely; the slow EMA
  reacts more slowly.
- **How it creates signals:** A **crossover** — when the fast EMA moves
  *above* the slow EMA, it signals a potential trend change to UP.
  When it moves *below*, it signals DOWN.
- **Implementation:** `backend/app/services/indicators.py` —
  seeded with a simple SMA of the first `period` samples, then
  recursive: `price × k + previous × (1 − k)` where `k = 2/(period+1)`.

### RSI — Relative Strength Index, Wilder (period 14)

- **What it measures:** Momentum on a 0–100 scale by comparing the
  magnitude of recent gains to recent losses.
- **How it's used:** 50 is neutral. Above 50 suggests bullish momentum;
  below 50 suggests bearish momentum. The strategy only takes:
  - BUY signals when RSI is **between 50 and 70** (trending up but
    not yet overbought).
  - SELL signals when RSI is **between 30 and 50** (trending down but
    not yet oversold).
- **Why:** This avoids buying at the peak of euphoria or selling at the
  bottom of a panic — a classic low-risk filter.
- **Implementation:** Wilder's RSI (the same formula TradingView and
  Binance charts use). First RSI value is SMA-based, then running
  smoothed with the same period weight.

### MACD — Moving Average Convergence Divergence (12/26/9)

- **What it measures:** The difference between the fast and slow EMAs
  (the MACD line), a signal EMA of the MACD line, and a histogram
  (MACD line − signal line).
- **How it's used:** The strategy checks the **histogram sign**:
  - BUY only when MACD histogram is **positive** (momentum is up).
  - SELL only when MACD histogram is **negative** (momentum is down).
- **Why:** This is an additional coherence filter — it prevents buying
  when the moving averages crossed but the overall momentum hasn't
  turned positive yet.
- **Implementation:** Built from the same EMA function used for the
  fast/slow EMAs (no separate indicator).

### ATR — Average True Range, Wilder (period 14)

- **What it measures:** Volatility — the average size of price moves
  (accounting for gaps and intra-range moves).
- **How it's used:** All risk parameters are defined in ATR units
  rather than fixed dollar or percentage values:
  - **Stop loss** = entry ± 1.5 × ATR
  - **Take profit** = entry ± 3.0 × ATR
  - → Fixed **2:1 reward-to-risk** on every trade, regardless of the
    instrument's volatility.
- **Why:** Volatility-adjusted stops are the foundation of preservation
  — a $1,000 stop on a $30,000 instrument means something very
  different than a $1,000 stop on a $100 instrument. ATR normalises
  that.
- **Implementation:** True Range = max(high−low, |high−prevClose|,
  |low−prevClose|). ATR is the smoothed mean of TR values over the
  period.

---

## 3. The Full Signal Logic

### BUY condition (ALL must be true)

```
1. EMA(12) crossed ABOVE EMA(26) in this candle
   → previous candle: emaFast ≤ emaSlow
   → current candle:  emaFast > emaSlow

2. RSI(14) is between 50 and 70
   → RSI[i] >= 50 AND RSI[i] <= rsiUpper (default 70)

3. MACD histogram is positive
   → macdHist[i] > 0
```

### SELL condition (ALL must be true)

```
1. EMA(12) crossed BELOW EMA(26) in this candle
   → previous candle: emaFast ≥ emaSlow
   → current candle:  emaFast < emaSlow

2. RSI(14) is between 30 and 50
   → RSI[i] >= rsiLower (default 30) AND RSI[i] <= 50

3. MACD histogram is negative
   → macdHist[i] < 0
```

### When a signal fires, the output is:

| Field | How it's computed |
|---|---|
| **Entry** | Close price of the signal candle |
| **Stop Loss** | Entry − 1.5 × ATR (BUY) / Entry + 1.5 × ATR (SELL) |
| **Take Profit** | Entry + 3.0 × ATR (BUY) / Entry − 3.0 × ATR (SELL) |
| **Confidence** (0–100) | `round(trend × 0.4 + momentum × 0.35 + volume × 0.25) × dirCoherence × 100`, clamped 0–100. Then filtered: only signals ≥ `minConfidence` (default 55%) are emitted. |

### Confidence components

| Component | Formula | What it captures |
|---|---|---|
| **TrendScore** | `min(1, |emaSepDelta| / (price * 0.0015))` | How fast the EMAs are separating (trend strength) |
| **MomentumScore** | `min(1, |RSI − 50| / 20)` | How far RSI is from neutral — conviction in direction |
| **VolumeScore** | `min(1, max(0, (vol/volSma20 − 1)/1.5 + 0.3))` | Whether this bar traded heavier than average (confirmation) |
| **DirCoherence** | `1` if direction matches MACD sign, `0.3` if not | Penalty for contradicting the MACD momentum signal |

---

## 4. Backtest Engine

The backtester (`strategy.py` → `backtest()`) walks each signal forward
through subsequent candles and determines what happened:

1. **Take Profit hit?** Check if the candle's high (BUY) or low (SELL)
   exceeded the target level.
2. **Stop Loss hit?** Check if the candle's low (BUY) or high (SELL)
   exceeded the stop level.
3. **Ambiguous (both stop and target hit in the same candle)?**
   Assumed stop first (worst case).
4. **Neither hit within 60 bars?** Marked `TIMEOUT` — trade exited at
   the final candle's close. **Not included in the equity curve** (it
   is not pushed into portfolio equity; only TARGET and STOP trades
   affect equity).
5. **Position sizing:** 2% of current equity risked per trade (fixed-
   fractional). Stop distance determines position size; the R-multiple
   determines profit/loss as a multiple of risk.
6. **Equity curve:** Only resolved trades (TARGET/STOP) move the
   equity line. OPEN/TIMEOUT trades do NOT affect the curve — this
   keeps the backtest honest about unrealised vs realised P&L.

### Backtest output metrics (`summarize()`)

All shown on the `/analytics` page:

| Metric | Definition |
|---|---|
| **Win Rate (decided)** | TARGET / (TARGET + STOP) × 100 |
| **Win Rate (all closed)** | TARGET / (TARGET + STOP + TIMEOUT) × 100 |
| **Profit Factor** | Gross R from wins / absolute gross R from losses |
| **Expectancy** | Average R per decided trade |
| **Avg Win / Avg Loss** | Average R for winning vs losing trades |
| **Best / Worst Trade** | Highest and lowest R-multiple |
| **Max Win / Loss Streak** | Consecutive TARGET or STOP trades |
| **R-Multiple Distribution** | Bucketed histogram: ≤−1.5, −1.5 to −0.5, −0.5 to 0, 0 to 0.5, 0.5 to 1.5, 1.5 to 3, > 3 |
| **Confidence Calibration** | For each confidence band (0–40, 40–55, 55–70, 70–85, 85–100), how many trades and what win rate did they produce? |
| **Per-Symbol Stats** | Win rate, total R, avg R, trade count per symbol |

---

## 5. ML Integration — is there any?

**No. The current engine is 100% rule-based with zero ML.**

The file `backend/app/services/ml.py` is an empty placeholder:

```python
def is_ml_enabled() -> bool: return False

def predict(features) -> None:
    """Placeholder: returns None until a model is registered."""
    return None
```

This is by design — the rule-based strategy is the baseline. You
validate that the pipeline works (data flows, signals fire, trades are
tracked, analytics are meaningful) *before* layering ML on top.

---

## 6. Step-by-Step Plan to Add ML

### What you'll need

- **200–300+ labelled trades** with outcome (TARGET = 1, STOP = 0) and
  features (RSI, EMA slope, ATR, MACD hist, volume ratio, confidence
  components). Each resolved trade in `/analytics` already has these.
- **Scikit-learn** is already installed in `backend/` dependencies.

### Phase A — collect labelled trades

1. Run paper mode for **2–4 weeks** across BTC, ETH, SOL, BNB on 1h
   candles. Let trades accumulate.
2. Export the trade data: the `/api/analytics` endpoint returns every
   trade with feature data embedded in each `BacktestTrade.signal`
   object (entry, exit, confidence, RSI, ATR, EMAs, etc.).
3. Write a short Python script to call the local API and dump a CSV:

   ```python
   import httpx, csv
   r = httpx.get("http://localhost:8000/api/analytics",
       params={"symbols": "BTCUSDT,ETHUSDT,SOLUSDT,BNBUSDT", "interval": "1h", "limit": 600})
   data = r.json()
   with open("trades.csv", "w", newline="") as f:
       w = csv.DictWriter(f, fieldnames=["symbol","rsi","atr","emaFast","emaSlow",
                                          "macdHist","confidence","rMultiple","outcome"])
       w.writeheader()
       for t in data["trades"]:
           if t["status"] in ("TARGET","STOP"):
               sig = t["signal"]
               w.writerow({"symbol":sig["symbol"],"rsi":sig["rsi"],"atr":sig["atr"],
                           "emaFast":sig["emaFast"],"emaSlow":sig["emaSlow"],
                           "macdHist":sig["macdHist"],"confidence":sig["confidence"],
                           "rMultiple":t["rMultiple"],
                           "outcome":1 if t["status"]=="TARGET" else 0})
   ```

### Phase B — train a model

4. Open `backend/app/services/ml.py` — that's the only file you need
   to change for the ML integration.
5. Add code to **load the CSV**, train a **100-tree Random Forest**
   (or XGBoost) on the 10-ish numeric features with binary target
   (win=1, loss=0).

   A clean skeleton:

   ```python
   import os, joblib, pandas as pd
   from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor

   _MODEL_PATH = os.path.join(os.path.dirname(__file__), "model.pkl")
   _model = None

   def load_model():
       global _model
       if _model is None and os.path.exists(_MODEL_PATH):
           _model = joblib.load(_MODEL_PATH)

   def train_model(csv_path: str):
       df = pd.read_csv(csv_path)
       features = ["rsi","atr","emaFast","emaSlow","macdHist","confidence"]
       X = df[features]
       y = df["outcome"]
       model = RandomForestClassifier(n_estimators=100, max_depth=6, random_state=42)
       model.fit(X, y)
       joblib.dump(model, _MODEL_PATH)
       global _model
       _model = model
   ```

6. Run the training script from the project root:
   ```bash
   cd backend
   source .venv/bin/activate
   python -c "from app.services.ml import train_model; train_model('trades.csv')"
   ```
   This saves a `model.pkl` file alongside `ml.py`.

### Phase C — integrate with the strategy

7. **Set `is_ml_enabled() -> True`** once `_model` is loaded.
8. **Implement `predict(features) -> float`** that calls
   `model.predict_proba(features)[:, 1]` and returns the probability
   of winning (the "ML confidence").
9. **Blend** the ML prediction with the rule-based confidence in
   `strategy.py`. A simple approach:

   ```python
   from .ml import is_ml_enabled, predict as ml_predict

   # Inside analyze(), after computing rule_confidence:
   if is_ml_enabled():
       feat = [[rsi, atr, emaFast, emaSlow, macdHist, rule_confidence]]
       ml_score = ml_predict(feat)  # 0–1
       # Blend with a configurable weight
       ml_weight = 0.0  # start at 0 and gradually increase
       final_confidence = (1 - ml_weight) * rule_confidence + ml_weight * ml_score * 100
   ```

   Start with `ml_weight = 0` (ML doesn't affect decisions) and a
   **separate `/analytics` entry** that shows the ML-based win rate
   vs the rule-based win rate side by side. Only increase `ml_weight`
   when the ML version is convincingly better on paper.

10. **Retrain monthly** as new trades accumulate. The model needs fresh
    data to stay relevant — market regimes change, and an old model can
    become a liability.

### Implementation notes

- Scikit-learn (Random Forest) vs XGBoost vs a simple logistic
  regression: start with the simplest model that shows improvement.
  Random Forest is robust to overfitting and requires minimal feature
  engineering. XGBoost is more powerful but requires more tuning.
- The `/analytics` page already shows **confidence calibration** (does
  higher confidence = higher win rate?). This is the natural place to
  compare rule-based vs ML-augmented performance — add a second
  calibration chart when ML is active.
- The `ml.py` placeholder imports are already in the project
  dependencies (`scikit-learn` is in `pyproject.toml`). You do not
  need to install anything extra.

---

## 7. Key Files Reference

| File | Purpose |
|---|---|
| `backend/app/services/indicators.py` | Pure indicator functions: `ema()`, `rsi()`, `atr()`, `macd()`, `sma()`, `slope()` |
| `backend/app/services/strategy.py` | Signal logic: `analyze()`, `backtest()`, `snapshot()`, `summarize()`, `DEFAULT_PARAMS`, `params_from_query()` |
| `backend/app/services/ml.py` | ML placeholder: `is_ml_enabled()`, `predict()` (empty — your plug point) |
| `backend/app/services/binance.py` | Binance REST client (httpx async) |
| `backend/app/api/analytics.py` | `/api/analytics` — multi-symbol backtest + summary |
| `backend/app/api/signals.py` | `/api/signals` — real-time signal feed |
| `frontend/src/lib/ws.ts` | WebSocket client — live chart/prices/depth |
| `frontend/src/routes/analytics.tsx` | The /analytics page — confidence calibration, R-distribution, trade ledger |

---

## 8. Tuneable Parameters

All defaults live in `DEFAULT_PARAMS` in `strategy.py` and are editable
from the `/settings` UI (frontend sends them as query params to the
backend):

| Parameter | Default | What it changes |
|---|---|---|
| `emaFast` | 12 | Fast EMA period — lower = more sensitive |
| `emaSlow` | 26 | Slow EMA period — higher = smoother trend filter |
| `rsiPeriod` | 14 | RSI lookback — lower = more responsive (less smooth) |
| `atrPeriod` | 14 | ATR lookback — lower = stop tighter to recent volatility |
| `atrStopMult` | 1.5 | Stop distance in ATR — higher = wider stops (fewer SL hits) |
| `rrRatio` | 2 | Reward-to-risk — target = stopDist × rrRatio |
| `rsiLower` | 30 | RSI oversold floor — lower = more room for SELL entry |
| `rsiUpper` | 70 | RSI overbought ceiling — higher = more room for BUY entry |
| `minConfidence` | 55 | Minimum confidence to emit a signal — higher = fewer but stronger signals |

---

## 9. FAQ

**Q: If there's no ML, why does the dashboard say "AI"?**
The "Neural" name is aspirational — the project is designed to support
ML in the future. The engine is honestly described as rule-based
throughout the dashboard and code.

**Q: Can I add a different strategy alongside this one?**
Yes. Each strategy is a function with signature
`analyze(klines, symbol, params) -> Signal[]`. You can write a second
one (e.g., Bollinger Bands mean-reversion) in a separate file in
`app/services/` and call it from a new endpoint in `app/api/`. The
frontend's `/analytics` page already groups by strategy name — when
the second strategy exists, it will produce a separate row.

**Q: Will ML guarantee better results?**
No. ML adds tuning complexity and the risk of overfitting. The rule-
based engine may well outperform a poorly-trained model. The value of
ML is detecting non-obvious patterns at scale across many
symbols/timeframes — it's an addition, not a replacement. Always
compare a human-readable baseline (the current rule engine) against
any ML variant before trusting it.
