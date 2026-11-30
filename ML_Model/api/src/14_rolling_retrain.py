"""
14_rolling_retrain.py
─────────────────────────────────────────────────────────────────────────────
Production retraining pipeline for the LSTM price-direction model.

WHY THIS EXISTS
───────────────
The research model (Stage 13) was trained on a fixed historical dataset
(Jan 2020 – Oct 2026). Bitcoin market dynamics shift over time — volatility
regimes, correlation structures, and price behaviour that held in 2021 may
not hold in 2027. A model trained on stale data degrades silently.

This script solves two problems:

  PROBLEM 1 — Data explosion
    Naively appending new candles forever means the data file grows by
    ~8,760 rows per year. After 5 years that is ~100,000 rows. The LSTM
    sequence builder becomes slow, and old data from a structurally different
    market dilutes what the model learns from recent conditions.

    SOLUTION: Sliding 5-year window.
      Keep only the most recent 43,800 rows (24 h × 365 days × 5 years).
      When new candles arrive: append → sort → drop oldest → trim to 43,800.
      Why 5 years:
        - 43,000+ LSTM sequences — excellent for reliable training (~35,000 train)
        - Covers at least one complete Bitcoin 4-year halving cycle (bull + bear)
        - Captures multiple regime transitions for robust regime-aware learning
        - Recent enough to reflect current market dynamics
      Why NOT downsampling (every Nth row): LSTM needs consecutive hourly rows.
        Gaps break sequence integrity. Hourly resolution must be preserved.
      Why NOT daily aggregation: changes the prediction task. A model trained
        on mixed granularity cannot be deployed for hourly prediction.

  PROBLEM 2 — Model staleness
    A fixed model trained in October 2026 becomes increasingly unreliable as
    the market evolves into 2027 and beyond. Bitcoin volatility and regime
    frequency can shift materially within months.

    SOLUTION: Monthly retrain on the latest 2-year window.
      Why monthly:
        - Bitcoin regime can shift meaningfully in 2–4 weeks
        - 720 new rows per month — enough new signal to justify retraining
        - Not so frequent that training cost is prohibitive (CPU: ~15 min)
      Model swap policy — validation gating:
        New model is deployed ONLY if val_balanced_accuracy >= current model.
        If worse: keep the old model and log a warning.
        Reason: Prevents a bad training cycle (e.g. extreme volatility outlier
        month) from corrupting the live prediction service.

  PROBLEM 3 — Volatility threshold drift
    The regime-detection threshold (75th percentile of volatility_24h) was
    computed from fold-17 training data (Jan 2020 – Jul 2026). Bitcoin's
    baseline volatility changes decade-to-decade. Using a 2022-era threshold
    on 2027 data would systematically misclassify regimes.

    SOLUTION: Refit the threshold on each retrain window.
      Recompute the 75th percentile of volatility_24h from the current
      2-year window's TRAINING portion (first 80%) only.

USAGE
─────
    # First run — bootstrap from research data
    python src/14_rolling_retrain.py --bootstrap

    # Monthly scheduled run (cron / task scheduler)
    python src/14_rolling_retrain.py

    # Force retrain regardless of validation gate
    python src/14_rolling_retrain.py --force

    # Dry run — fetch and process data but do not save or swap model
    python src/14_rolling_retrain.py --dry-run

REQUIREMENTS
────────────
    pip install tensorflow pandas numpy scikit-learn joblib requests

FILE LAYOUT (relative to project root)
───────────────────────────────────────
    data/live/
        candles_rolling.csv      — the 2-year rolling candle store (OHLCV only)
        features_rolling.csv     — features recomputed on each retrain
        vol_threshold.json       — current vol threshold + metadata

    models/production/
        lstm_current.keras       — the active model served by the API
        lstm_current_scaler.pkl  — StandardScaler fitted on current train window
        model_metadata.json      — val_bal_acc, window start/end, retrain date

    models/archive/
        lstm_YYYY_MM.keras       — previous models (kept for manual rollback)
        lstm_YYYY_MM_scaler.pkl

    logs/
        retrain_log.csv          — full audit trail of every retrain attempt
"""

from __future__ import annotations

import argparse
import json
import shutil
import warnings
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import requests
from sklearn.metrics import balanced_accuracy_score
from sklearn.preprocessing import StandardScaler

warnings.filterwarnings("ignore")

# ── constants ────────────────────────────────────────────────────────────────

ROOT           = Path(__file__).resolve().parent.parent
LIVE_DIR       = ROOT / "data" / "live"
PROD_DIR       = ROOT / "models" / "production"
ARCHIVE_DIR    = ROOT / "models" / "archive"
LOG_DIR        = ROOT / "logs"

CANDLES_FILE   = LIVE_DIR / "candles_rolling.csv"
FEATURES_FILE  = LIVE_DIR / "features_rolling.csv"
VOL_FILE       = LIVE_DIR / "vol_threshold.json"
MODEL_FILE     = PROD_DIR / "lstm_current.keras"
SCALER_FILE    = PROD_DIR / "lstm_current_scaler.pkl"
META_FILE      = PROD_DIR / "model_metadata.json"
LOG_FILE       = LOG_DIR  / "retrain_log.csv"

# Window: 5 years of hourly data
# Why 5 years:
#   - Covers at least one complete Bitcoin 4-year halving cycle (bull + bear)
#   - 43,800 rows → ~43,752 LSTM sequences → ~35,000 training sequences
#   - Recent enough to reflect current market dynamics
#   - Old enough to include multiple regime transitions for robust learning
WINDOW_HOURS   = 24 * 365 * 5        # 43,800 rows

# Train / validation split inside the window
# The MOST RECENT 20% is always validation — chronological, never random
TRAIN_FRAC     = 0.80

# LSTM architecture — identical to Stage 13
SEQ_LEN        = 48
LSTM_UNITS_1   = 64
LSTM_UNITS_2   = 32
DROPOUT        = 0.3
DENSE_UNITS    = 16
LEARNING_RATE  = 1e-3
BATCH_SIZE     = 256
MAX_EPOCHS     = 100
PATIENCE       = 10
SEED           = 42

# Volatility percentile for regime threshold — matches Stage 5
VOL_PERCENTILE = 0.75

# Binance
BINANCE_URL    = "https://api.binance.com/api/v3/klines"
SYMBOL         = "BTCUSDT"
INTERVAL       = "1h"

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


# ── 1. Data ingestion ─────────────────────────────────────────────────────────

def fetch_new_candles(since: pd.Timestamp | None, limit: int = 1000) -> pd.DataFrame:
    """
    Fetch candles from Binance since the last stored timestamp.
    Uses paginated requests to get all missing hours.
    """
    all_rows = []
    start_ms = int(since.timestamp() * 1000) + 3_600_000 if since else None

    while True:
        params = {"symbol": SYMBOL, "interval": INTERVAL, "limit": limit}
        if start_ms:
            params["startTime"] = start_ms

        resp = requests.get(BINANCE_URL, params=params, timeout=15)
        resp.raise_for_status()
        raw = resp.json()
        if not raw:
            break

        all_rows.extend(raw)
        last_open = raw[-1][0]
        start_ms = last_open + 3_600_000  # advance one hour

        if len(raw) < limit:
            break  # no more pages

    if not all_rows:
        return pd.DataFrame()

    cols = ["open_time", "open", "high", "low", "close", "volume",
            "close_time", "quote_volume", "num_trades",
            "taker_buy_base_vol", "taker_buy_quote_vol", "ignore"]
    df = pd.DataFrame(all_rows, columns=cols)
    df["timestamp"] = pd.to_datetime(df["open_time"], unit="ms", utc=True)

    for c in ["open", "high", "low", "close", "volume",
              "quote_volume", "taker_buy_base_vol", "taker_buy_quote_vol"]:
        df[c] = df[c].astype(float)
    df["num_trades"] = df["num_trades"].astype(int)

    # Drop the most recent candle — it may still be forming
    df = df.iloc[:-1]
    return df[["timestamp", "open", "high", "low", "close", "volume",
               "quote_volume", "num_trades",
               "taker_buy_base_vol", "taker_buy_quote_vol"]].copy()


def update_rolling_store(new_candles: pd.DataFrame, dry_run: bool = False) -> pd.DataFrame:
    """
    Append new candles to the rolling store and trim to WINDOW_HOURS.

    The trim strategy (drop oldest) is chosen over:
      - Downsampling: would break LSTM sequence continuity
      - Aggregation: would change the prediction task granularity

    Returns the updated rolling candle DataFrame.
    """
    if CANDLES_FILE.exists():
        existing = pd.read_csv(CANDLES_FILE)
        existing["timestamp"] = pd.to_datetime(existing["timestamp"], utc=True)
    else:
        existing = pd.DataFrame()

    if new_candles.empty:
        print("  No new candles to add.")
        return existing

    combined = pd.concat([existing, new_candles], ignore_index=True)
    combined = combined.drop_duplicates("timestamp").sort_values("timestamp").reset_index(drop=True)

    # TRIM: keep only the most recent WINDOW_HOURS rows
    if len(combined) > WINDOW_HOURS:
        dropped = len(combined) - WINDOW_HOURS
        combined = combined.iloc[-WINDOW_HOURS:].reset_index(drop=True)
        print(f"  Trimmed {dropped} oldest rows — window now {len(combined):,} rows")

    if not dry_run:
        LIVE_DIR.mkdir(parents=True, exist_ok=True)
        combined.to_csv(CANDLES_FILE, index=False)
        print(f"  Rolling store: {len(combined):,} rows "
              f"({combined['timestamp'].iloc[0].date()} → "
              f"{combined['timestamp'].iloc[-1].date()})")
    return combined


# ── 2. Feature engineering ────────────────────────────────────────────────────
# Identical formulas to Stage 4 (04_engineer_features.py).
# Reusing the SAME formulas is critical — training/serving skew is the
# most dangerous silent bug in a live ML system.

def compute_features(df: pd.DataFrame) -> pd.DataFrame:
    """Compute all 35 features on the full rolling candle DataFrame."""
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
        df["taker_buy_ratio"]     = np.nan
        df["taker_buy_imbalance"] = np.nan

    if "num_trades" in df.columns and df["num_trades"].gt(0).any():
        df["average_trade_size"] = df["quote_volume"] / df["num_trades"].replace(0, np.nan)
    else:
        df["average_trade_size"] = np.nan

    candle_range = h - l
    body         = (c - o).abs()
    df["candle_body_pct"]  = body / candle_range.replace(0, np.nan)
    df["candle_range_pct"] = candle_range / c.replace(0, np.nan)
    df["upper_wick_ratio"] = (h - pd.concat([c,o], axis=1).max(axis=1)
                              ) / candle_range.replace(0, np.nan)
    df["lower_wick_ratio"] = (pd.concat([c,o], axis=1).min(axis=1) - l
                              ) / candle_range.replace(0, np.nan)
    df["close_location"]   = (c - l) / candle_range.replace(0, np.nan)

    # Next-hour direction label (1=UP, 0=DOWN/flat) — needed for training
    df["target"] = (c.shift(-1) > c).astype(int)

    return df


# ── 3. Train / val split ──────────────────────────────────────────────────────

def split_window(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    Split the feature DataFrame into training and validation sets.

    WHY 80/20 TIME-ORDERED (never random):
      Random shuffling would leak future information into training — a row
      from 2027-Q1 could appear in the training set while an earlier row from
      2026-Q4 is in validation. That is data leakage.

    WHY THE 20% IS ALWAYS THE MOST RECENT DATA:
      We want to test whether the model works on the most recent market
      conditions — the same conditions it will face in production.

    WHY NOT A FIXED VALIDATION PERIOD (e.g. always last 3 months):
      As the window slides month by month, a fixed-size validation period
      naturally contains the latest data. 20% of 17,520 rows = 3,504 rows
      ≈ 4.9 months. This is longer than the research val fold (3 months),
      which is acceptable for a production setting.
    """
    split_idx = int(len(df) * TRAIN_FRAC)
    return df.iloc[:split_idx].copy(), df.iloc[split_idx:].copy()


# ── 4. Volatility threshold ───────────────────────────────────────────────────

def fit_vol_threshold(train_df: pd.DataFrame) -> float:
    """
    Refit the 75th-percentile volatility threshold on training data only.

    WHY REFIT EVERY CYCLE:
      Bitcoin's baseline volatility changes over time. The threshold computed
      on 2020-2026 data (~0.0066) may no longer reflect market conditions in
      2027+. Using a stale threshold systematically misclassifies regimes,
      causing the model's training distribution to differ from live data.

    WHY TRAINING DATA ONLY (not full window):
      Using validation data to fit the threshold would be data leakage —
      the threshold would be tuned on data the model is evaluated against.
    """
    vol = train_df["volatility_24h"].dropna()
    threshold = float(vol.quantile(VOL_PERCENTILE))
    return threshold


# ── 5. Sequence builder ───────────────────────────────────────────────────────

def build_sequences(df: pd.DataFrame, scaler: StandardScaler | None = None,
                    fit_scaler: bool = False
                    ) -> tuple[np.ndarray, np.ndarray, StandardScaler]:
    """
    Build overlapping 48-hour sequences for LSTM input.

    Sequences that span a gap in timestamps (> 1 hour between consecutive rows)
    are dropped. This matches the gap-handling logic from Stage 13 exactly.
    """
    df = df.reset_index(drop=True)
    values     = df[ALL_FEATURES].to_numpy(dtype=float)
    targets    = df["target"].to_numpy(dtype=int)
    timestamps = df["timestamp"].to_numpy()

    if fit_scaler:
        scaler = StandardScaler()
        finite = np.isfinite(values).all(axis=1)
        scaler.fit(values[finite])
    values = scaler.transform(values)
    values = np.clip(values, -10, 10)

    X_list, y_list = [], []
    n = len(df)
    for i in range(SEQ_LEN - 1, n - 1):  # -1 because target is next hour
        window_ts = timestamps[i - SEQ_LEN + 1 : i + 1]
        diffs = np.diff(window_ts).astype("timedelta64[h]").astype(int)
        if np.any(diffs != 1):
            continue
        window = values[i - SEQ_LEN + 1 : i + 1]
        if not np.isfinite(window).all():
            continue
        X_list.append(window)
        y_list.append(targets[i])

    if not X_list:
        return np.empty((0, SEQ_LEN, len(ALL_FEATURES))), np.empty(0), scaler

    return (np.array(X_list, dtype=np.float32),
            np.array(y_list, dtype=np.int32),
            scaler)


# ── 6. LSTM model ─────────────────────────────────────────────────────────────

def build_model() -> "tf.keras.Model":
    """
    Identical architecture to Stage 13 — do not change between research
    and production. Architecture drift would invalidate comparisons.
    """
    import tensorflow as tf
    tf.random.set_seed(SEED)
    model = tf.keras.Sequential([
        tf.keras.layers.Input(shape=(SEQ_LEN, len(ALL_FEATURES))),
        tf.keras.layers.LSTM(LSTM_UNITS_1, return_sequences=True,
                             kernel_regularizer=tf.keras.regularizers.l2(1e-4)),
        tf.keras.layers.Dropout(DROPOUT),
        tf.keras.layers.LSTM(LSTM_UNITS_2, return_sequences=False,
                             kernel_regularizer=tf.keras.regularizers.l2(1e-4)),
        tf.keras.layers.Dropout(DROPOUT),
        tf.keras.layers.Dense(DENSE_UNITS, activation="relu"),
        tf.keras.layers.Dense(1, activation="sigmoid"),
    ])
    model.compile(
        optimizer=tf.keras.optimizers.Adam(LEARNING_RATE),
        loss="binary_crossentropy",
        metrics=["AUC"],
    )
    return model


def train_model(X_train, y_train, X_val, y_val):
    """
    Train with early stopping on validation balanced accuracy.
    Returns trained model and best val balanced accuracy.
    """
    import tensorflow as tf
    tf.random.set_seed(SEED)
    np.random.seed(SEED)

    model   = build_model()
    best_ba = -np.inf
    wait    = 0
    best_w  = None

    for epoch in range(MAX_EPOCHS):
        idx = np.random.permutation(len(X_train))
        model.fit(X_train[idx], y_train[idx],
                  batch_size=BATCH_SIZE, epochs=1, verbose=0)

        prob = model.predict(X_val, verbose=0).flatten()
        pred = (prob >= 0.5).astype(int)
        ba   = balanced_accuracy_score(y_val, pred) if len(np.unique(y_val)) > 1 \
               else float((y_val == pred).mean())

        if ba > best_ba + 1e-5:
            best_ba = ba
            wait    = 0
            best_w  = model.get_weights()
        else:
            wait += 1

        if (epoch + 1) % 10 == 0:
            print(f"    Epoch {epoch+1:3d} | val_bal_acc={ba:.4f} | "
                  f"best={best_ba:.4f} | patience={wait}/{PATIENCE}")

        if wait >= PATIENCE:
            print(f"    Early stop at epoch {epoch+1}. Best val_bal_acc={best_ba:.4f}")
            break

    if best_w:
        model.set_weights(best_w)
    return model, best_ba


# ── 7. Model swap ─────────────────────────────────────────────────────────────

def load_current_meta() -> dict:
    if META_FILE.exists():
        with open(META_FILE) as f:
            return json.load(f)
    return {"val_balanced_accuracy": 0.0, "trained_on": None}


def archive_current_model() -> None:
    """Move the current production model to archive before replacing it."""
    if MODEL_FILE.exists():
        stamp = datetime.now(timezone.utc).strftime("%Y_%m")
        ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
        shutil.copy(MODEL_FILE,  ARCHIVE_DIR / f"lstm_{stamp}.keras")
        shutil.copy(SCALER_FILE, ARCHIVE_DIR / f"lstm_{stamp}_scaler.pkl")
        print(f"  Archived current model as lstm_{stamp}.keras")


def save_new_model(model, scaler, vol_threshold: float,
                   val_ba: float, window_start: str, window_end: str,
                   dry_run: bool = False) -> None:
    if dry_run:
        print("  [DRY RUN] Would save new model — skipping write")
        return
    PROD_DIR.mkdir(parents=True, exist_ok=True)
    model.save(MODEL_FILE)
    joblib.dump(scaler, SCALER_FILE)
    meta = {
        "val_balanced_accuracy": val_ba,
        "trained_on":  datetime.now(timezone.utc).isoformat(),
        "window_start": window_start,
        "window_end":   window_end,
        "vol_threshold": vol_threshold,
        "seq_len":       SEQ_LEN,
        "window_hours":  WINDOW_HOURS,   # 43,800 — 5-year sliding window
    }
    with open(META_FILE, "w") as f:
        json.dump(meta, f, indent=2)
    vol_data = {"threshold": vol_threshold,
                "updated":   datetime.now(timezone.utc).isoformat(),
                "percentile": VOL_PERCENTILE}
    with open(VOL_FILE, "w") as f:
        json.dump(vol_data, f, indent=2)
    print(f"  New model saved. val_bal_acc={val_ba:.4f}")


# ── 8. Logging ────────────────────────────────────────────────────────────────

def log_retrain(result: dict, dry_run: bool = False) -> None:
    if dry_run:
        return
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    row = pd.DataFrame([result])
    if LOG_FILE.exists():
        row.to_csv(LOG_FILE, mode="a", header=False, index=False)
    else:
        row.to_csv(LOG_FILE, index=False)


# ── 9. Main pipeline ──────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Monthly rolling retrain for the LSTM price-direction model."
    )
    parser.add_argument("--bootstrap", action="store_true",
                        help="First-run setup: copies research data to live store "
                             "and trains an initial production model.")
    parser.add_argument("--force", action="store_true",
                        help="Deploy new model even if val_bal_acc is lower.")
    parser.add_argument("--dry-run", action="store_true",
                        help="Fetch and process data but do not save anything.")
    args = parser.parse_args()

    try:
        import tensorflow as tf
    except ImportError:
        raise SystemExit("TensorFlow not installed. Run: pip install tensorflow")

    now_str = datetime.now(timezone.utc).isoformat()
    print(f"\n{'='*60}")
    print(f"  LSTM Rolling Retrain Pipeline")
    print(f"  {now_str}")
    print(f"  Mode: {'BOOTSTRAP' if args.bootstrap else 'MONTHLY UPDATE'}"
          f"{' [DRY RUN]' if args.dry_run else ''}"
          f"{' [FORCE DEPLOY]' if args.force else ''}")
    print(f"{'='*60}\n")

    # ── step 1: get latest candles ──
    print("[1] Fetching new candles from Binance …")
    if args.bootstrap:
        # On bootstrap, copy research data to live store
        research_candles = ROOT / "data" / "processed" / "btc_usdt_1h_clean.csv"
        if research_candles.exists():
            src = pd.read_csv(research_candles)
            # The research CSV uses Binance's long column names, but
            # compute_features() and fetch_new_candles() use the short ones.
            # Without this rename, 4 features are all-NaN and every row is
            # dropped, so bootstrap ends with 0 training rows.
            src = src.rename(columns={
                "number_of_trades":       "num_trades",
                "taker_buy_base_volume":  "taker_buy_base_vol",
                "quote_asset_volume":     "quote_volume",
                "taker_buy_quote_volume": "taker_buy_quote_vol",
            })
            src["timestamp"] = pd.to_datetime(src["timestamp"], utc=True)
            LIVE_DIR.mkdir(parents=True, exist_ok=True)
            # Keep only the most recent WINDOW_HOURS rows
            src = src.sort_values("timestamp").tail(WINDOW_HOURS)
            if not args.dry_run:
                src.to_csv(CANDLES_FILE, index=False)
            print(f"    Bootstrap: loaded {len(src):,} rows from research data")
            last_ts = src["timestamp"].iloc[-1]
        else:
            raise FileNotFoundError(
                f"Research candle file not found: {research_candles}\n"
                f"Run Stage 2 (02_clean_data.py) first.")
    else:
        last_ts = None
        if CANDLES_FILE.exists():
            existing = pd.read_csv(CANDLES_FILE, usecols=["timestamp"])
            last_ts = pd.to_datetime(existing["timestamp"].iloc[-1], utc=True)
            print(f"    Last stored candle: {last_ts}")
        new_candles = fetch_new_candles(since=last_ts)
        print(f"    Fetched {len(new_candles):,} new candles")
        rolling = update_rolling_store(new_candles, dry_run=args.dry_run)
        if rolling.empty or len(rolling) < SEQ_LEN * 10:
            print("  Insufficient data for training. Exiting.")
            return

    # ── step 2: load rolling candle store ──
    print("\n[2] Loading rolling candle store …")
    rolling = pd.read_csv(CANDLES_FILE) if not args.dry_run else pd.read_csv(CANDLES_FILE)
    rolling["timestamp"] = pd.to_datetime(rolling["timestamp"], utc=True)
    print(f"    {len(rolling):,} rows | "
          f"{rolling['timestamp'].iloc[0].date()} → "
          f"{rolling['timestamp'].iloc[-1].date()}")

    # ── step 3: compute features ──
    print("\n[3] Computing features …")
    featured = compute_features(rolling.copy())
    # Drop last row — target is undefined (no next candle yet)
    featured = featured.iloc[:-1].copy()
    featured = featured.dropna(subset=ALL_FEATURES + ["target"])
    print(f"    {len(featured):,} rows with valid features and targets")
    if not args.dry_run:
        LIVE_DIR.mkdir(parents=True, exist_ok=True)
        featured.to_csv(FEATURES_FILE, index=False)

    # ── step 4: train / val split ──
    print("\n[4] Splitting into train / validation (80/20 time-ordered) …")
    train_df, val_df = split_window(featured)
    print(f"    Train: {len(train_df):,} rows "
          f"({train_df['timestamp'].iloc[0].date()} → "
          f"{train_df['timestamp'].iloc[-1].date()})")
    print(f"    Val:   {len(val_df):,} rows "
          f"({val_df['timestamp'].iloc[0].date()} → "
          f"{val_df['timestamp'].iloc[-1].date()})")

    # ── step 5: refit volatility threshold ──
    print("\n[5] Refitting volatility threshold on training data …")
    vol_threshold = fit_vol_threshold(train_df)
    print(f"    New vol threshold (75th pct): {vol_threshold:.8f}")
    print(f"    Previous threshold: "
          f"{load_current_meta().get('vol_threshold', 'N/A')}")

    # ── step 6: build sequences ──
    print("\n[6] Building LSTM sequences …")
    X_train, y_train, scaler = build_sequences(train_df, fit_scaler=True)
    X_val,   y_val,   _      = build_sequences(val_df,   scaler=scaler)
    print(f"    Train sequences: {len(X_train):,}  "
          f"UP rate: {y_train.mean():.3f}")
    print(f"    Val sequences:   {len(X_val):,}    "
          f"UP rate: {y_val.mean():.3f}")

    if len(X_train) < 1000:
        print("  WARNING: Very few training sequences — model may not converge.")

    # ── step 7: train ──
    print(f"\n[7] Training LSTM (max {MAX_EPOCHS} epochs, patience {PATIENCE}) …")
    model, new_val_ba = train_model(X_train, y_train, X_val, y_val)
    print(f"    New model val_balanced_accuracy: {new_val_ba:.4f}")

    # ── step 8: validation gate ──
    print("\n[8] Validation gate …")
    current_meta   = load_current_meta()
    current_val_ba = current_meta.get("val_balanced_accuracy", 0.0)
    print(f"    Current model val_bal_acc: {current_val_ba:.4f}")
    print(f"    New    model val_bal_acc: {new_val_ba:.4f}")

    swap = new_val_ba >= current_val_ba or args.force
    reason = ("new model is better or equal" if new_val_ba >= current_val_ba
              else "FORCED by --force flag")

    if swap:
        print(f"    ✅ DEPLOYING new model ({reason})")
        archive_current_model()
        save_new_model(
            model, scaler, vol_threshold, new_val_ba,
            window_start=str(train_df["timestamp"].iloc[0].date()),
            window_end=str(val_df["timestamp"].iloc[-1].date()),
            dry_run=args.dry_run,
        )
    else:
        print(f"    ⚠️  KEEPING current model — new model is worse "
              f"({new_val_ba:.4f} < {current_val_ba:.4f})")
        print(f"    This may indicate a noisy training period. Check retrain_log.csv")

    # ── step 9: log ──
    log_entry = {
        "timestamp":        now_str,
        "window_rows":      len(featured),
        "train_sequences":  len(X_train),
        "val_sequences":    len(X_val),
        "new_val_bal_acc":  new_val_ba,
        "current_val_bal_acc": current_val_ba,
        "new_vol_threshold": vol_threshold,
        "model_swapped":    swap,
        "swap_reason":      reason if swap else "new model worse than current",
        "dry_run":          args.dry_run,
    }
    log_retrain(log_entry, dry_run=args.dry_run)
    print(f"\n  Logged to {LOG_FILE}")
    print(f"\n{'='*60}")
    print(f"  Pipeline complete. Model {'DEPLOYED' if swap else 'NOT CHANGED'}.")
    print(f"{'='*60}\n")


if __name__ == "__main__":
    main()
