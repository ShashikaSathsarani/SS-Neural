"""
api/predictor.py
─────────────────────────────────────────────────────────────────────────────
FastAPI prediction server for the LSTM BTC/USDT hourly direction model.

Serves a single endpoint:  GET /predict
Returns JSON with the current-hour direction prediction, probability,
confidence label, regime, and model metadata.

Your chart UI calls this endpoint every hour (or whenever a new candle closes)
and renders the result as an overlay on the price chart.

HOW IT FITS INTO THE SYSTEM
────────────────────────────
  Binance API  →  this server  →  your chart UI

  Every hour:
    1. A new candle closes on Binance.
    2. This server fetches the last 210 candles (enough for all features).
    3. Computes all 35 features on the most recent closed candle.
    4. Loads the current production LSTM from models/production/.
    5. Runs predict_proba → returns P(UP), signal, regime, confidence.

  Monthly (separate process — 14_rolling_retrain.py):
    - Retrains on a fresh 2-year rolling window.
    - Swaps the model file if the new model is better.
    - This server reloads the model on the next request automatically.

WHY FastAPI:
  - Lightest Python web framework for ML serving
  - Auto-generates /docs (Swagger UI) for testing
  - Async-ready — can handle multiple chart clients simultaneously
  - Runs with:  uvicorn api.predictor:app --host 0.0.0.0 --port 8000

USAGE
─────
    pip install fastapi uvicorn requests tensorflow scikit-learn joblib pandas numpy

    # Start the server
    uvicorn api.predictor:app --host 0.0.0.0 --port 8000 --reload

    # Test it
    curl http://localhost:8000/predict
    curl http://localhost:8000/health
    curl http://localhost:8000/model_info

ENVIRONMENT
───────────
    Set PROJECT_ROOT environment variable to override auto-detection.
    export PROJECT_ROOT=/path/to/bitcoin-regime-research
"""

from __future__ import annotations

import json
import os
import warnings
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import requests

warnings.filterwarnings("ignore")

# FastAPI — imported lazily so the module is importable even without it installed
try:
    from fastapi import FastAPI, HTTPException
    from fastapi.middleware.cors import CORSMiddleware
    _FASTAPI_AVAILABLE = True
except ImportError:
    _FASTAPI_AVAILABLE = False
    print("WARNING: FastAPI not installed. Run: pip install fastapi uvicorn")

# ── paths ─────────────────────────────────────────────────────────────────────

def _find_root() -> Path:
    env = os.environ.get("PROJECT_ROOT")
    if env:
        return Path(env)
    # Walk up from this file until we find RESEARCH_PLAN.md
    candidate = Path(__file__).resolve()
    for _ in range(6):
        candidate = candidate.parent
        if (candidate / "RESEARCH_PLAN.md").exists():
            return candidate
    # Fallback: two levels above api/
    return Path(__file__).resolve().parent.parent


ROOT       = _find_root()
PROD_DIR   = ROOT / "models" / "production"
MODEL_FILE = PROD_DIR / "lstm_current.keras"
SCALER_FILE= PROD_DIR / "lstm_current_scaler.pkl"
META_FILE  = PROD_DIR / "model_metadata.json"
VOL_FILE   = ROOT / "data" / "live" / "vol_threshold.json"

# Fallback constants used when model_metadata.json is absent
# (e.g. when first bootstrapping before 14_rolling_retrain.py has run)
FALLBACK_VOL_THRESHOLD  = 0.00660869   # fold-17 training 75th pct
FALLBACK_CONF_THRESHOLD = 0.55         # Stage 10 validated threshold for LR/XGB
                                       # NOTE: a proper LSTM threshold (Stage 13c)
                                       # will override this once derived

BINANCE_URL   = "https://api.binance.com/api/v3/klines"
SYMBOL        = "BTCUSDT"
INTERVAL      = "1h"
CANDLES_FETCH = 1000   # Binance max per request.
                       # WHY NOT 210: the LSTM needs 48 consecutive rows with ALL
                       # features valid. SMA-200 only becomes valid at row 200, so
                       # 210 candles (209 closed) left 38 of the 48 rows NaN and
                       # /predict always returned 422. 1000 candles also lets the
                       # EMA-200 warm up so it matches the values seen in training.
SEQ_LEN       = 48     # must match training

ALL_FEATURES = [
    "return_1h", "return_3h", "return_6h", "return_12h", "return_24h",
    "rsi_14", "macd_pct", "macd_signal_pct", "macd_hist_pct",
    "close_sma_10_dist", "close_ema_10_dist",
    "close_sma_20_dist", "close_ema_20_dist",
    "close_sma_50_dist", "close_ema_50_dist",
    "close_sma_200_dist", "close_ema_200_dist",
    "ema_50_200_spread",
    "volatility_6h", "volatility_24h", "volatility_72h",
    "atr_14_pct", "bollinger_width_20", "bollinger_position_20",
    "relative_volume_24h", "volume_change_1h", "relative_trades_24h",
    "taker_buy_ratio", "taker_buy_imbalance", "average_trade_size",
    "candle_body_pct", "candle_range_pct",
    "upper_wick_ratio", "lower_wick_ratio", "close_location",
]


# ── model loader ──────────────────────────────────────────────────────────────

class ModelState:
    """
    Holds the current production model, scaler, and metadata.
    Reloads automatically when the model file changes on disk
    (e.g. after 14_rolling_retrain.py swaps in a new model).

    WHY NOT @lru_cache:
      lru_cache caches permanently. We need to detect file changes so the
      server picks up a newly retrained model without restarting.
    """
    def __init__(self):
        self._model       = None
        self._scaler      = None
        self._meta        = {}
        self._model_mtime = 0.0

    def _needs_reload(self) -> bool:
        if not MODEL_FILE.exists():
            return False
        mtime = MODEL_FILE.stat().st_mtime
        return mtime != self._model_mtime

    def get(self):
        if self._needs_reload():
            self._reload()
        return self._model, self._scaler, self._meta

    def _reload(self):
        try:
            import tensorflow as tf
            print(f"[ModelState] Loading model from {MODEL_FILE} …")
            self._model  = tf.keras.models.load_model(str(MODEL_FILE))
            self._scaler = joblib.load(SCALER_FILE)
            if META_FILE.exists():
                with open(META_FILE) as f:
                    self._meta = json.load(f)
            self._model_mtime = MODEL_FILE.stat().st_mtime
            print(f"[ModelState] Model loaded. "
                  f"val_bal_acc={self._meta.get('val_balanced_accuracy','?')}")
        except Exception as e:
            print(f"[ModelState] Load failed: {e}")
            self._model  = None
            self._scaler = None


_model_state = ModelState()


# ── data fetching ─────────────────────────────────────────────────────────────

def fetch_candles() -> pd.DataFrame:
    """
    Fetch the last 210 closed hourly candles from Binance.
    210 is chosen because EMA-200 needs 200 prior rows, plus 10 buffer.
    """
    params = {"symbol": SYMBOL, "interval": INTERVAL, "limit": CANDLES_FETCH}
    resp = requests.get(BINANCE_URL, params=params, timeout=10)
    resp.raise_for_status()
    raw = resp.json()

    cols = ["open_time", "open", "high", "low", "close", "volume",
            "close_time", "quote_volume", "num_trades",
            "taker_buy_base_vol", "taker_buy_quote_vol", "ignore"]
    df = pd.DataFrame(raw, columns=cols)
    df["timestamp"] = pd.to_datetime(df["open_time"], unit="ms", utc=True)

    for c in ["open", "high", "low", "close", "volume",
              "quote_volume", "taker_buy_base_vol", "taker_buy_quote_vol"]:
        df[c] = df[c].astype(float)
    df["num_trades"] = df["num_trades"].astype(int)

    # Drop the most recent candle — it may still be forming (open candle)
    # WHY: An open candle has an incomplete close price, which would corrupt
    # the return and feature calculations for the current hour
    return df.iloc[:-1].sort_values("timestamp").reset_index(drop=True)


# ── feature engineering ───────────────────────────────────────────────────────
# Exact copy of 14_rolling_retrain.py compute_features().
# They MUST stay identical. If you update one, update both.

def compute_features(df: pd.DataFrame) -> pd.DataFrame:
    c = df["close"]
    o = df["open"]
    h = df["high"]
    l = df["low"]
    v = df["volume"]

    df["return_1h"]  = c.pct_change(1)
    df["return_3h"]  = c.pct_change(3)
    df["return_6h"]  = c.pct_change(6)
    df["return_12h"] = c.pct_change(12)
    df["return_24h"] = c.pct_change(24)

    delta    = c.diff()
    gain     = delta.clip(lower=0)
    loss     = (-delta).clip(lower=0)
    avg_gain = gain.ewm(com=13, min_periods=14, adjust=False).mean()
    avg_loss = loss.ewm(com=13, min_periods=14, adjust=False).mean()
    rs       = avg_gain / avg_loss.replace(0, np.nan)
    df["rsi_14"] = 100 - (100 / (1 + rs))

    ema12 = c.ewm(span=12, adjust=False).mean()
    ema26 = c.ewm(span=26, adjust=False).mean()
    macd  = ema12 - ema26
    sig   = macd.ewm(span=9, adjust=False).mean()
    hist  = macd - sig
    df["macd_pct"]        = macd / c.replace(0, np.nan)
    df["macd_signal_pct"] = sig  / c.replace(0, np.nan)
    df["macd_hist_pct"]   = hist / c.replace(0, np.nan)

    for n, kind in [(10,"sma"),(10,"ema"),(20,"sma"),(20,"ema"),
                    (50,"sma"),(50,"ema"),(200,"sma"),(200,"ema")]:
        ma = c.rolling(n).mean() if kind=="sma" else c.ewm(span=n, adjust=False).mean()
        df[f"close_{kind}_{n}_dist"] = (c - ma) / ma.replace(0, np.nan)

    ema50  = c.ewm(span=50,  adjust=False).mean()
    ema200 = c.ewm(span=200, adjust=False).mean()
    df["ema_50_200_spread"] = (ema50 - ema200) / ema200.replace(0, np.nan)

    log_ret = np.log(c / c.shift(1))
    df["volatility_6h"]  = log_ret.rolling(6).std()
    df["volatility_24h"] = log_ret.rolling(24).std()
    df["volatility_72h"] = log_ret.rolling(72).std()

    tr  = pd.concat([h-l, (h-c.shift(1)).abs(), (l-c.shift(1)).abs()], axis=1).max(axis=1)
    atr = tr.ewm(com=13, min_periods=14, adjust=False).mean()
    df["atr_14_pct"] = atr / c.replace(0, np.nan)

    sma20 = c.rolling(20).mean()
    std20 = c.rolling(20).std()
    upper = sma20 + 2 * std20
    lower = sma20 - 2 * std20
    bw    = upper - lower
    df["bollinger_width_20"]    = bw / sma20.replace(0, np.nan)
    df["bollinger_position_20"] = (c - lower) / bw.replace(0, np.nan)

    vol_ma24 = v.rolling(24).mean()
    df["relative_volume_24h"] = v / vol_ma24.replace(0, np.nan)
    df["volume_change_1h"]    = v.pct_change(1)

    if "num_trades" in df.columns:
        trades_ma24 = df["num_trades"].rolling(24).mean()
        df["relative_trades_24h"] = df["num_trades"] / trades_ma24.replace(0, np.nan)
    else:
        df["relative_trades_24h"] = np.nan

    if "taker_buy_base_vol" in df.columns:
        df["taker_buy_ratio"]     = df["taker_buy_base_vol"] / v.replace(0, np.nan)
        df["taker_buy_imbalance"] = (df["taker_buy_base_vol"] - (v - df["taker_buy_base_vol"])
                                    ) / v.replace(0, np.nan)
    else:
        df["taker_buy_ratio"] = df["taker_buy_imbalance"] = np.nan

    if "num_trades" in df.columns and df["num_trades"].gt(0).any():
        df["average_trade_size"] = df["quote_volume"] / df["num_trades"].replace(0, np.nan)
    else:
        df["average_trade_size"] = np.nan

    candle_range = h - l
    body         = (c - o).abs()
    df["candle_body_pct"]  = body / candle_range.replace(0, np.nan)
    df["candle_range_pct"] = candle_range / c.replace(0, np.nan)
    df["upper_wick_ratio"] = (h - pd.concat([c,o],axis=1).max(axis=1)
                              ) / candle_range.replace(0, np.nan)
    df["lower_wick_ratio"] = (pd.concat([c,o],axis=1).min(axis=1) - l
                              ) / candle_range.replace(0, np.nan)
    df["close_location"]   = (c - l) / candle_range.replace(0, np.nan)
    return df


# ── regime detection ──────────────────────────────────────────────────────────

def detect_regime(row: pd.Series, vol_threshold: float) -> str:
    """
    Assign the market regime for the current hour.
    Identical rule to Stage 5 (05_detect_regimes.py):
      Trend:  EMA50/EMA200 spread >= 0 → Bull, else Bear
      Vol:    volatility_24h >= threshold → HighVol, else LowVol
    """
    is_bull     = row["ema_50_200_spread"] >= 0
    is_high_vol = row["volatility_24h"] >= vol_threshold
    if     is_bull and not is_high_vol: return "Bull_LowVol"
    if     is_bull and     is_high_vol: return "Bull_HighVol"
    if not is_bull and not is_high_vol: return "Bear_LowVol"
    return "Bear_HighVol"


# ── sequence builder ──────────────────────────────────────────────────────────

def build_live_sequence(df: pd.DataFrame, scaler) -> np.ndarray | None:
    """
    Build a single 48-hour sequence from the last rows of the feature DataFrame.
    Returns None if the sequence contains gaps or NaN values.
    """
    if len(df) < SEQ_LEN:
        return None

    window    = df.iloc[-SEQ_LEN:]
    timestamps= window["timestamp"].to_numpy()
    diffs     = np.diff(timestamps).astype("timedelta64[h]").astype(int)
    if np.any(diffs != 1):
        return None  # gap in the last 48 hours

    values = window[ALL_FEATURES].to_numpy(dtype=float)
    if not np.isfinite(values).all():
        return None

    values = scaler.transform(values)
    values = np.clip(values, -10, 10)
    return values.reshape(1, SEQ_LEN, len(ALL_FEATURES)).astype(np.float32)


# ── confidence labelling ──────────────────────────────────────────────────────

def confidence_label(prob_up: float, threshold: float) -> tuple[str, bool]:
    """
    Convert raw probability to a human-readable confidence label.
    Returns (label, above_threshold).

    The 0.55 threshold is the Stage 10 validated threshold for LR/XGB.
    For the LSTM, this is a provisional threshold — Stage 13c (LSTM-specific
    threshold selection) will refine it. Use with that caveat.
    """
    prob_decisive = max(prob_up, 1 - prob_up)
    above = prob_decisive >= threshold

    if prob_decisive >= 0.70:
        label = "VERY HIGH (≥70%) — rare, treat with care"
    elif prob_decisive >= 0.60:
        label = "HIGH (60–70%)"
    elif prob_decisive >= threshold:
        label = f"MODERATE ({threshold*100:.0f}–60%) — above threshold"
    else:
        label = f"LOW (<{threshold*100:.0f}%) — below threshold, no signal"
    return label, above


# ── FastAPI application ───────────────────────────────────────────────────────

if _FASTAPI_AVAILABLE:
    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def _lifespan(_app):
        # WHY: the model used to load on the FIRST request. On Windows,
        # importing TensorFlow + loading the model + Keras' first predict()
        # can take 30 s+, so the backend's first call timed out
        # ("ReadTimeout"). Loading and warming up here means the server only
        # reports "Application startup complete" once it is ready to answer fast.
        model, _, _ = _model_state.get()
        if model is not None:
            try:
                model.predict(
                    np.zeros((1, SEQ_LEN, len(ALL_FEATURES)), dtype=np.float32),
                    verbose=0,
                )
                print("[ModelState] Warm-up prediction done — ready.")
            except Exception as e:  # warm-up is best effort
                print(f"[ModelState] Warm-up skipped: {e}")
        else:
            print("[ModelState] No model loaded — /predict will return 503 "
                  "until 14_rolling_retrain.py --bootstrap has been run.")
        yield

    app = FastAPI(
        lifespan=_lifespan,
        title="BTC/USDT Direction Predictor",
        description=(
            "Hourly next-candle direction prediction using a rolling-retrained LSTM. "
            "Research model: ~54% balanced accuracy. "
            "NOT a trading signal — fees exceed the edge at typical frequency."
        ),
        version="1.0.0",
    )

    # Allow your chart UI to call this API from a browser
    # WHY CORS: Browsers block cross-origin requests by default.
    # Update 'allow_origins' to your chart domain in production.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],   # restrict to your chart domain in production
        allow_methods=["GET"],
        allow_headers=["*"],
    )

    @app.get("/health")
    def health():
        """Simple health check — confirms the server is running."""
        model, _, meta = _model_state.get()
        return {
            "status": "ok",
            "model_loaded": model is not None,
            "model_trained_on": meta.get("trained_on", "unknown"),
        }

    @app.get("/model_info")
    def model_info():
        """Return metadata about the currently loaded model."""
        _, _, meta = _model_state.get()
        vol_data   = {}
        if VOL_FILE.exists():
            with open(VOL_FILE) as f:
                vol_data = json.load(f)
        return {
            "model_metadata": meta,
            "vol_threshold":  vol_data,
            "seq_len":        SEQ_LEN,
            "features":       len(ALL_FEATURES),
            "disclaimer":     (
                "Research model. ~54% balanced accuracy. "
                "Not a profitable trading signal — transaction fees exceed the edge."
            ),
        }

    @app.get("/predict")
    def predict():
        """
        Main prediction endpoint.

        Returns the direction prediction for the NEXT hour based on the
        most recently closed Binance candle.

        Response fields:
          signal_candle_time  — the closed candle the prediction is based on
          close_price         — close price of that candle
          regime              — current market regime (Bull/Bear × Low/High Vol)
          prob_up             — P(next close > current close)
          prob_down           — P(next close <= current close)
          prediction          — 'UP' or 'DOWN' (raw 0.5 threshold)
          signal              — 'UP', 'DOWN', or 'NO_SIGNAL' (confidence filtered)
          confidence_label    — human-readable confidence description
          above_threshold     — whether confidence meets the threshold
          model_trained_on    — when the production model was last retrained
          disclaimer          — research warning
        """
        # ── load model ──
        model, scaler, meta = _model_state.get()
        if model is None:
            raise HTTPException(
                status_code=503,
                detail=(
                    "Production model not loaded. "
                    "Run 14_rolling_retrain.py --bootstrap first, "
                    "then ensure models/production/lstm_current.keras exists."
                )
            )

        # ── load thresholds ──
        vol_threshold  = meta.get("vol_threshold",  FALLBACK_VOL_THRESHOLD)
        conf_threshold = FALLBACK_CONF_THRESHOLD  # provisional — Stage 13c will update this

        # ── fetch candles ──
        try:
            candles = fetch_candles()
        except Exception as e:
            raise HTTPException(status_code=502,
                                detail=f"Binance API error: {e}")

        if len(candles) < SEQ_LEN + 10:
            raise HTTPException(status_code=422,
                                detail=f"Only {len(candles)} candles available; "
                                       f"need at least {SEQ_LEN + 10}.")

        # ── compute features ──
        featured = compute_features(candles.copy())
        last     = featured.iloc[-1]

        # ── detect regime ──
        regime = detect_regime(last, vol_threshold)

        # ── build sequence ──
        seq = build_live_sequence(featured, scaler)
        if seq is None:
            raise HTTPException(
                status_code=422,
                detail="Could not build a valid 48-hour sequence. "
                       "Check for gaps in Binance data."
            )

        # ── predict ──
        raw_prob  = float(model.predict(seq, verbose=0)[0][0])
        prob_up   = raw_prob
        prob_down = 1.0 - prob_up
        prediction= "UP" if prob_up >= 0.5 else "DOWN"

        conf_label, above = confidence_label(prob_up, conf_threshold)
        signal = prediction if above else "NO_SIGNAL"

        return {
            "signal_candle_time":  last["timestamp"].isoformat(),
            "close_price":         float(candles["close"].iloc[-1]),
            "regime":              regime,
            "prob_up":             round(prob_up,   4),
            "prob_down":           round(prob_down, 4),
            "prediction":          prediction,
            "signal":              signal,
            "confidence_label":    conf_label,
            "above_threshold":     above,
            "confidence_threshold": conf_threshold,
            "vol_threshold":       vol_threshold,
            "model_trained_on":    meta.get("trained_on", "unknown"),
            "model_window_start":  meta.get("window_start", "unknown"),
            "model_window_end":    meta.get("window_end",   "unknown"),
            "server_time_utc":     datetime.now(timezone.utc).isoformat(),
            "disclaimer": (
                "Research model — ~54% balanced accuracy. "
                "Confidence threshold (0.55) is provisional for LSTM; "
                "derived from LR/XGB Stage 10 analysis. "
                "Not a profitable trading signal."
            ),
        }
