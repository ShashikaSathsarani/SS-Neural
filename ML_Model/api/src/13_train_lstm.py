"""
13_train_lstm.py
────────────────────────────────────────────────────────────────────
Stage 13 — LSTM model for next-hour BTC/USDT price direction prediction.

Fits within the existing research pipeline:
  - Uses the same 35 features from Stage 4
  - Uses the same walk-forward fold structure from Stage 6
  - Uses the same leakage-safe train/val/test split rules
  - Reports the same metrics as Stage 8 (balanced_accuracy, accuracy,
    roc_auc, log_loss) so results are directly comparable
  - Uses the same StandardScaler fitted on training data only

Design decisions
────────────────
Sequence length  : 48 hours lookback (2 days of hourly candles)
                   Captures short-term momentum, intraday cycles, and
                   the 24h patterns visible in Bitcoin.
                   Change SEQ_LEN to try other values (24, 72, 168).

Architecture     : Stacked LSTM → Dropout → Dense(1) → Sigmoid
                   Kept intentionally simple to match the research spirit.
                   No attention, no transformer — a clean LSTM baseline.

Training         : Early stopping on validation balanced accuracy.
                   Scaler fitted on training rows only (no leakage).

Experiment       : One global model per fold (equivalent to Experiment A).
                   Add regime branching later if needed.

Run from project root
─────────────────────
    python src/13_train_lstm.py

    # Run just one fold to test first
    python src/13_train_lstm.py --fold 1

    # Change sequence length
    python src/13_train_lstm.py --seq-len 24

    # Use GPU if available (automatic — no flag needed)

Requirements
────────────
    pip install tensorflow pandas numpy scikit-learn

    TensorFlow 2.x (CPU or GPU). If you only have CPU, training
    will be slower but still manageable (~10–20 min per fold).
"""

from __future__ import annotations

import argparse
import json
import re
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import (
    accuracy_score, balanced_accuracy_score, f1_score,
    roc_auc_score, log_loss, confusion_matrix,
)
from sklearn.preprocessing import StandardScaler

warnings.filterwarnings("ignore")

# ── paths (same convention as Stage 8) ───────────────────────────────────────
ROOT           = Path(__file__).resolve().parent.parent
FEATURES_FILE  = ROOT / "data/processed/btc_usdt_1h_regime_inputs.csv"
FOLDS_DIR      = ROOT / "data/processed/walk_forward"
SELECTION_DIR  = ROOT / "results/feature_selection"
OUTPUT_DIR     = ROOT / "results/lstm_training"
MODELS_DIR     = ROOT / "models/stage13"

# ── hyperparameters ───────────────────────────────────────────────────────────
SEQ_LEN        = 48      # hours of lookback per sequence
LSTM_UNITS_1   = 64      # units in first LSTM layer
LSTM_UNITS_2   = 32      # units in second LSTM layer
DROPOUT        = 0.3     # dropout after each LSTM layer
DENSE_UNITS    = 16      # units in the intermediate dense layer
LEARNING_RATE  = 1e-3
BATCH_SIZE     = 256
MAX_EPOCHS     = 100
PATIENCE       = 10      # early stopping patience (epochs)
SEED           = 42

# ── all 35 features — same order as Stage 8 ──────────────────────────────────
ALL_FEATURES = [
    "return_1h", "return_3h", "return_6h", "return_12h", "return_24h",
    "rsi_14",
    "macd_pct", "macd_signal_pct", "macd_hist_pct",
    "close_sma_10_dist", "close_ema_10_dist",
    "close_sma_20_dist", "close_ema_20_dist",
    "close_sma_50_dist", "close_ema_50_dist",
    "close_sma_200_dist", "close_ema_200_dist",
    "ema_50_200_spread",
    "volatility_6h", "volatility_24h", "volatility_72h",
    "atr_14_pct",
    "bollinger_width_20", "bollinger_position_20",
    "relative_volume_24h", "volume_change_1h",
    "relative_trades_24h",
    "taker_buy_ratio", "taker_buy_imbalance", "average_trade_size",
    "candle_body_pct", "candle_range_pct",
    "upper_wick_ratio", "lower_wick_ratio",
    "close_location",
]

REGIMES = {0: "Bear_LowVol", 1: "Bear_HighVol",
           2: "Bull_LowVol", 3: "Bull_HighVol"}


# ── 1. Data loading (identical leakage checks to Stage 8) ────────────────────

def load_original(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path)
    df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True, errors="raise")
    df["row_id"] = np.arange(len(df), dtype=np.int64)
    return df.set_index("row_id", drop=False)


def load_fold_members(path: Path, source: pd.DataFrame) -> pd.DataFrame:
    members = pd.read_csv(path)
    members["timestamp"] = pd.to_datetime(members["timestamp"], utc=True)
    src = source.loc[members["row_id"].to_numpy()]
    out = members[["row_id", "timestamp", "target", "regime_id"]].copy()
    for f in ALL_FEATURES:
        out[f] = src[f].to_numpy(dtype=float)
    return out.reset_index(drop=True)


def validate_no_leakage(train: pd.DataFrame, val: pd.DataFrame,
                        test: pd.DataFrame, fold: int) -> None:
    """Confirm chronological order and no timestamp overlap."""
    assert train["timestamp"].max() < val["timestamp"].min(), \
        f"Fold {fold}: train/val overlap"
    assert val["timestamp"].max() < test["timestamp"].min(), \
        f"Fold {fold}: val/test overlap"
    # Label purging: last training target cannot bleed into validation
    assert (train["timestamp"].max() + pd.Timedelta(hours=1)
            < val["timestamp"].min()), \
        f"Fold {fold}: label leakage across train/val boundary"
    ids = [set(df["row_id"]) for df in (train, val, test)]
    assert not (ids[0] & ids[1]) and not (ids[0] & ids[2]) and not (ids[1] & ids[2]), \
        f"Fold {fold}: row_id duplication across splits"


# ── 2. Sequence builder ───────────────────────────────────────────────────────

def build_sequences(data: pd.DataFrame, seq_len: int,
                    scaler: StandardScaler | None = None,
                    fit_scaler: bool = False
                    ) -> tuple[np.ndarray, np.ndarray, StandardScaler]:
    """
    Convert a flat DataFrame into overlapping sequences for LSTM input.

    Shape: X → (n_samples, seq_len, n_features)
           y → (n_samples,)

    The target for sequence ending at row i is data['target'].iloc[i].
    Sequences are built in chronological order — no shuffling here.

    Scaling is fitted on training data only and applied to val/test.

    IMPORTANT — gap handling:
    Sequences must not span missing-hour gaps. We rebuild the sequence
    array and drop any sequence that crosses a gap (consecutive timestamps
    more than 1 hour apart within the window).
    """
    values = data[ALL_FEATURES].to_numpy(dtype=float)
    targets = data["target"].to_numpy(dtype=int)
    timestamps = data["timestamp"].to_numpy()

    # Fit or apply scaler
    if fit_scaler:
        scaler = StandardScaler()
        # Only finite values used to fit — replace NaN temporarily
        finite_mask = np.isfinite(values).all(axis=1)
        scaler.fit(values[finite_mask])
    values = scaler.transform(values)
    # Clip extreme values after scaling to prevent gradient explosion
    values = np.clip(values, -10, 10)

    X_list, y_list = [], []
    n = len(data)

    for i in range(seq_len - 1, n):
        window_ts = timestamps[i - seq_len + 1 : i + 1]
        # Check for gaps within this window
        diffs = np.diff(window_ts).astype("timedelta64[h]").astype(int)
        if np.any(diffs != 1):
            # Window crosses a missing-hour gap — skip this sequence
            continue
        window = values[i - seq_len + 1 : i + 1]
        if not np.isfinite(window).all():
            # Still has NaN (insufficient history at start) — skip
            continue
        X_list.append(window)
        y_list.append(targets[i])

    if not X_list:
        return np.empty((0, seq_len, len(ALL_FEATURES))), np.empty(0), scaler

    return np.array(X_list, dtype=np.float32), np.array(y_list, dtype=np.int32), scaler


# ── 3. Model definition ───────────────────────────────────────────────────────

def build_lstm_model(seq_len: int, n_features: int,
                     lstm_units_1: int = LSTM_UNITS_1,
                     lstm_units_2: int = LSTM_UNITS_2,
                     dropout: float = DROPOUT,
                     dense_units: int = DENSE_UNITS,
                     learning_rate: float = LEARNING_RATE) -> "tf.keras.Model":
    """
    Stacked LSTM architecture:

    Input (seq_len, n_features)
        │
    LSTM(64, return_sequences=True)   ← keeps sequence for second LSTM
        │
    Dropout(0.3)
        │
    LSTM(32, return_sequences=False)  ← collapses to single vector
        │
    Dropout(0.3)
        │
    Dense(16, relu)
        │
    Dense(1, sigmoid)                 ← P(UP)
        │
    Output (scalar probability)

    Loss: binary_crossentropy (matches the binary UP/DOWN task)
    Metric: AUC tracked during training for early stopping reference
    """
    import tensorflow as tf
    tf.random.set_seed(SEED)

    model = tf.keras.Sequential([
        tf.keras.layers.Input(shape=(seq_len, n_features)),

        tf.keras.layers.LSTM(lstm_units_1, return_sequences=True,
                             kernel_regularizer=tf.keras.regularizers.l2(1e-4)),
        tf.keras.layers.Dropout(dropout),

        tf.keras.layers.LSTM(lstm_units_2, return_sequences=False,
                             kernel_regularizer=tf.keras.regularizers.l2(1e-4)),
        tf.keras.layers.Dropout(dropout),

        tf.keras.layers.Dense(dense_units, activation="relu"),
        tf.keras.layers.Dense(1, activation="sigmoid"),
    ])

    model.compile(
        optimizer=tf.keras.optimizers.Adam(learning_rate=learning_rate),
        loss="binary_crossentropy",
        metrics=["AUC"],
    )
    return model


# ── 4. Metrics (identical to Stage 8) ────────────────────────────────────────

def compute_metrics(y_true: np.ndarray, prob_up: np.ndarray) -> dict:
    y = np.asarray(y_true, dtype=int)
    p = np.asarray(prob_up, dtype=float)
    if len(y) == 0:
        return {"n": 0, "accuracy": None, "balanced_accuracy": None,
                "f1_up": None, "f1_macro": None,
                "roc_auc": None, "log_loss": None,
                "tn": None, "fp": None, "fn": None, "tp": None}
    pred = (p >= 0.5).astype(int)
    both = len(np.unique(y)) == 2
    tn, fp, fn, tp = confusion_matrix(y, pred, labels=[0, 1]).ravel()
    return {
        "n": int(len(y)),
        "accuracy":          float(accuracy_score(y, pred)),
        "balanced_accuracy": float(balanced_accuracy_score(y, pred)) if both else None,
        "f1_up":             float(f1_score(y, pred, zero_division=0)),          # UP class
        "f1_macro":          float(f1_score(y, pred, average="macro",            # both classes
                                            zero_division=0)),
        "roc_auc":           float(roc_auc_score(y, p)) if both else None,
        "log_loss":          float(log_loss(y, np.clip(p, 1e-15, 1 - 1e-15),
                                            labels=[0, 1])),
        "tn": int(tn), "fp": int(fp), "fn": int(fn), "tp": int(tp),
    }


# ── 5. Custom callback: early stop on balanced accuracy ───────────────────────

class BalancedAccuracyEarlyStopping:
    """
    Monitor validation balanced accuracy instead of loss.
    Keras built-in EarlyStopping can only track metrics that Keras
    computes internally. Balanced accuracy requires a custom callback.
    """
    def __init__(self, X_val, y_val, patience: int = PATIENCE):
        self.X_val   = X_val
        self.y_val   = y_val
        self.patience = patience
        self.best_ba  = -np.inf
        self.wait     = 0
        self.best_weights = None
        self.stop_epoch   = 0

    def on_epoch_end(self, epoch: int, model) -> bool:
        """Returns True if training should stop."""
        prob = model.predict(self.X_val, verbose=0).flatten()
        pred = (prob >= 0.5).astype(int)
        if len(np.unique(self.y_val)) < 2:
            ba = accuracy_score(self.y_val, pred)
        else:
            ba = balanced_accuracy_score(self.y_val, pred)

        if ba > self.best_ba + 1e-5:
            self.best_ba      = ba
            self.wait         = 0
            self.best_weights = model.get_weights()
            self.stop_epoch   = epoch
        else:
            self.wait += 1

        if self.wait >= self.patience:
            model.set_weights(self.best_weights)
            return True  # stop
        return False


# ── 6. Training loop — one fold ───────────────────────────────────────────────

def train_fold(fold: int, source: pd.DataFrame, args) -> dict:
    import tensorflow as tf
    tf.random.set_seed(SEED)
    np.random.seed(SEED)

    # Load splits
    train_df = load_fold_members(args.folds_dir / f"fold_{fold:02d}_train.csv", source)
    val_df   = load_fold_members(args.folds_dir / f"fold_{fold:02d}_val.csv",   source)
    test_df  = load_fold_members(args.folds_dir / f"fold_{fold:02d}_test.csv",  source)
    validate_no_leakage(train_df, val_df, test_df, fold)

    # Build sequences — scaler fitted on training data ONLY
    X_train, y_train, scaler = build_sequences(train_df, args.seq_len,
                                                fit_scaler=True)
    X_val,   y_val,   _      = build_sequences(val_df,   args.seq_len,
                                                scaler=scaler)
    X_test,  y_test,  _      = build_sequences(test_df,  args.seq_len,
                                                scaler=scaler)

    if len(X_train) == 0:
        raise ValueError(f"Fold {fold}: no valid training sequences "
                         f"(seq_len={args.seq_len} may be too long for train size)")

    print(f"\n  Fold {fold:02d} sequence counts:")
    print(f"    Train: {len(X_train):,}  |  Val: {len(X_val):,}  |  Test: {len(X_test):,}")
    print(f"    Sequence shape: {X_train.shape}")
    print(f"    Class balance — Train UP: {y_train.mean():.3f}  "
          f"Val UP: {y_val.mean():.3f}  Test UP: {y_test.mean():.3f}")

    # Build and train model
    model = build_lstm_model(args.seq_len, len(ALL_FEATURES))
    if fold == 1:
        model.summary()

    stopper = BalancedAccuracyEarlyStopping(X_val, y_val, patience=args.patience)

    best_epoch_log = []
    for epoch in range(args.epochs):
        # Shuffle training sequences each epoch (within-fold only — no cross-fold)
        idx = np.random.permutation(len(X_train))
        history = model.fit(
            X_train[idx], y_train[idx],
            batch_size=args.batch_size,
            epochs=1,
            verbose=0,
            validation_data=(X_val, y_val),
        )
        train_loss = history.history["loss"][0]

        # Compute val balanced accuracy manually
        val_prob = model.predict(X_val, verbose=0).flatten()
        val_pred = (val_prob >= 0.5).astype(int)
        val_ba   = balanced_accuracy_score(y_val, val_pred) \
                   if len(np.unique(y_val)) > 1 else accuracy_score(y_val, val_pred)

        best_epoch_log.append({
            "epoch": epoch + 1,
            "train_loss": train_loss,
            "val_balanced_accuracy": val_ba,
        })

        if (epoch + 1) % 5 == 0:
            print(f"    Epoch {epoch+1:3d}/{args.epochs} | "
                  f"loss={train_loss:.4f} | val_bal_acc={val_ba:.4f} | "
                  f"patience={stopper.wait}/{args.patience}")

        should_stop = stopper.on_epoch_end(epoch, model)
        if should_stop:
            print(f"    Early stop at epoch {epoch+1}. "
                  f"Best val_bal_acc={stopper.best_ba:.4f} "
                  f"(epoch {stopper.stop_epoch+1})")
            break

    # Evaluate on test set — using best weights (restored by early stopping)
    test_prob = model.predict(X_test, verbose=0).flatten()
    test_metrics = compute_metrics(y_test, test_prob)
    test_metrics["fold"] = fold
    test_metrics["model"] = "LSTM"
    test_metrics["experiment"] = "E_global_lstm"
    test_metrics["seq_len"] = args.seq_len
    test_metrics["best_val_balanced_accuracy"] = float(stopper.best_ba)
    test_metrics["best_epoch"] = int(stopper.stop_epoch + 1)

    # Per-regime test metrics
    regime_results = []
    for rid, rname in REGIMES.items():
        mask = (test_df.index >= args.seq_len - 1)  # only rows with valid sequences
        # Map test sequences back to regimes using the test_df regime_id
        # Sequences end at position i in test_df, so regime is test_df.iloc[i]
        seq_indices = []
        n_test = len(test_df)
        seq_i  = 0
        for i in range(args.seq_len - 1, n_test):
            window_ts = test_df["timestamp"].iloc[i - args.seq_len + 1 : i + 1].to_numpy()
            diffs = np.diff(window_ts).astype("timedelta64[h]").astype(int)
            if np.any(diffs != 1):
                continue
            seq_indices.append((seq_i, i))
            seq_i += 1

        regime_mask = np.array([
            test_df.iloc[i]["regime_id"] == rid
            for _, i in seq_indices
        ])
        if regime_mask.sum() == 0:
            continue
        r_metrics = compute_metrics(y_test[regime_mask], test_prob[regime_mask])
        r_metrics["fold"]    = fold
        r_metrics["model"]   = "LSTM"
        r_metrics["experiment"] = "E_global_lstm"
        r_metrics["regime"]  = rname
        regime_results.append(r_metrics)

    # Save fold outputs
    fold_dir = args.output_dir / f"fold_{fold:02d}"
    fold_dir.mkdir(parents=True, exist_ok=True)

    # Save predictions
    pred_df = pd.DataFrame({
        "fold":        fold,
        "experiment":  "E_global_lstm",
        "seq_end_idx": [i for _, i in seq_indices],
        "timestamp":   [test_df.iloc[i]["timestamp"] for _, i in seq_indices],
        "target":      y_test,
        "prob_up":     test_prob,
        "pred_up":     (test_prob >= 0.5).astype(int),
        "regime_id":   [test_df.iloc[i]["regime_id"] for _, i in seq_indices],
        "regime_label":[REGIMES[test_df.iloc[i]["regime_id"]] for _, i in seq_indices],
    })
    pred_df.to_csv(fold_dir / "lstm_test_predictions.csv", index=False)

    # Save epoch log
    pd.DataFrame(best_epoch_log).to_csv(fold_dir / "lstm_epoch_log.csv", index=False)

    # Save model weights
    if args.save_models:
        model_dir = args.models_dir / f"fold_{fold:02d}"
        model_dir.mkdir(parents=True, exist_ok=True)
        model.save(model_dir / "lstm_global.keras")

    print(f"\n  Fold {fold:02d} TEST results:")
    print(f"    n={test_metrics['n']}  "
          f"balanced_acc={test_metrics['balanced_accuracy']:.4f}  "
          f"accuracy={test_metrics['accuracy']:.4f}  "
          f"auc={test_metrics['roc_auc']:.4f}  "
          f"log_loss={test_metrics['log_loss']:.4f}")

    return test_metrics, regime_results


# ── 7. Main ───────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Stage 13 — LSTM for BTC/USDT hourly direction prediction."
    )
    parser.add_argument("--features",   type=Path, default=FEATURES_FILE)
    parser.add_argument("--folds-dir",  type=Path, default=FOLDS_DIR)
    parser.add_argument("--output-dir", type=Path, default=OUTPUT_DIR)
    parser.add_argument("--models-dir", type=Path, default=MODELS_DIR)
    parser.add_argument("--fold",       type=int,  default=None,
                        help="Run a single fold (e.g. --fold 17). "
                             "Omit to run all 17 folds.")
    parser.add_argument("--seq-len",    type=int,  default=SEQ_LEN,
                        help=f"Sequence length (lookback hours). Default: {SEQ_LEN}")
    parser.add_argument("--epochs",     type=int,  default=MAX_EPOCHS)
    parser.add_argument("--patience",   type=int,  default=PATIENCE)
    parser.add_argument("--batch-size", type=int,  default=BATCH_SIZE)
    parser.add_argument("--save-models", action="store_true",
                        help="Save trained .keras model files per fold")
    args = parser.parse_args()

    args.output_dir.mkdir(parents=True, exist_ok=True)

    # Discover folds
    fold_files = sorted(args.folds_dir.glob("fold_*_train.csv"))
    fold_ids   = []
    for f in fold_files:
        m = re.fullmatch(r"fold_(\d+)_train\.csv", f.name)
        if m:
            fold_ids.append(int(m.group(1)))
    folds_to_run = [args.fold] if args.fold else sorted(fold_ids)

    print(f"\n{'='*60}")
    print(f"  Stage 13 — LSTM Training")
    print(f"{'='*60}")
    print(f"  Folds to run:    {folds_to_run}")
    print(f"  Sequence length: {args.seq_len} hours")
    print(f"  Architecture:    LSTM({LSTM_UNITS_1}) → LSTM({LSTM_UNITS_2}) → Dense({DENSE_UNITS}) → Sigmoid")
    print(f"  Max epochs:      {args.epochs}  |  Early stop patience: {args.patience}")
    print(f"  Features:        {len(ALL_FEATURES)}")

    # Check TensorFlow
    try:
        import tensorflow as tf
        print(f"  TensorFlow:      {tf.__version__}")
        gpus = tf.config.list_physical_devices("GPU")
        print(f"  GPU available:   {'Yes — ' + str(len(gpus)) + ' device(s)' if gpus else 'No — using CPU'}")
    except ImportError:
        print("\n  ERROR: TensorFlow not installed.")
        print("  Run:  pip install tensorflow")
        return

    print(f"{'='*60}\n")

    source      = load_original(args.features)
    all_metrics = []
    all_regime  = []

    for fold in folds_to_run:
        print(f"\n{'─'*60}")
        print(f"  FOLD {fold:02d}")
        print(f"{'─'*60}")
        fold_metrics, regime_metrics = train_fold(fold, source, args)
        all_metrics.append(fold_metrics)
        all_regime.extend(regime_metrics)

    # ── Summary ──
    metrics_df = pd.DataFrame(all_metrics)
    metrics_df.to_csv(args.output_dir / "lstm_all_fold_test_scores.csv", index=False)

    regime_df = pd.DataFrame(all_regime)
    regime_df.to_csv(args.output_dir / "lstm_regime_test_scores.csv", index=False)

    # Fold-averaged summary (comparable to experiment_summary.csv from Stage 8)
    summary = {
        "experiment":              "E_global_lstm",
        "seq_len":                 args.seq_len,
        "folds":                   len(all_metrics),
        "mean_balanced_accuracy":  metrics_df["balanced_accuracy"].mean(),
        "std_balanced_accuracy":   metrics_df["balanced_accuracy"].std(),
        "mean_accuracy":           metrics_df["accuracy"].mean(),
        "mean_f1_up":              metrics_df["f1_up"].mean(),
        "mean_f1_macro":           metrics_df["f1_macro"].mean(),
        "mean_roc_auc":            metrics_df["roc_auc"].mean(),
        "mean_log_loss":           metrics_df["log_loss"].mean(),
        "mean_best_epoch":         metrics_df["best_epoch"].mean(),
    }
    pd.DataFrame([summary]).to_csv(
        args.output_dir / "lstm_experiment_summary.csv", index=False
    )

    print(f"\n{'='*60}")
    print(f"  LSTM EXPERIMENT SUMMARY — {len(all_metrics)} FOLDS")
    print(f"{'='*60}")
    print(f"  Mean balanced accuracy : {summary['mean_balanced_accuracy']:.4f}  "
          f"(±{summary['std_balanced_accuracy']:.4f})")
    print(f"  Mean accuracy          : {summary['mean_accuracy']:.4f}")
    print(f"  Mean ROC-AUC           : {summary['mean_roc_auc']:.4f}")
    print(f"  Mean log loss          : {summary['mean_log_loss']:.4f}")
    print(f"  Mean F1 (UP class)     : {summary['mean_f1_up']:.4f}")
    print(f"  Mean F1 (macro)        : {summary['mean_f1_macro']:.4f}")
    print(f"  Mean best epoch        : {summary['mean_best_epoch']:.1f}")
    print()
    print(f"  Comparable Stage 8 results (Logistic Regression):")
    print(f"    Experiment A — balanced acc: 0.5376  auc: 0.5544")
    print(f"    Experiment D — balanced acc: 0.5381  auc: 0.5512")
    print()
    print(f"  Results saved to: {args.output_dir}")
    print(f"{'='*60}\n")


if __name__ == "__main__":
    main()