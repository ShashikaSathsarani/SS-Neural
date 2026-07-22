"""Train classifier and regressor from the cleaned feature CSV.

Usage:
  python train_models.py --cleaned ../data/raw/btcusdt_1h_cleaned.csv --output ../models

The script will attempt to use XGBoost. If XGBoost is not available it
will fall back to scikit-learn's HistGradientBoosting estimators.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import joblib
import numpy as np
import pandas as pd
from sklearn.utils.class_weight import compute_sample_weight

try:
    import feature_calculate as fc
except Exception:
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import feature_calculate as fc

FEATURE_COLUMNS = [
    "return_5_normalized",
    "return_30_normalized",
    "rsi_14",
    "adx",
    "atr_normalized",
    "bb_position",
    "dist_from_ema200",
    "dist_from_high_20",
    "dist_from_low_20",
    "volume_ratio",
    "price_vs_vwap",
    "candle_body_ratio",
    "cvd_normalized",
    "hour_sin",
    "hour_cos",
]

ACTIVE_FEATURE_COLUMNS = FEATURE_COLUMNS.copy()

DEFAULT_PROCESSED_DENSE_CSV = (
    Path(__file__).resolve().parents[1]
    / "data"
    / "processed"
    / "btcusdt_1h_features_cleaned_labeled_dense.csv"
)


def build_partial_class_weights(y_cls: pd.Series, strength: float) -> np.ndarray:
    """Blend weights from uniform (0.0) to fully balanced (1.0)."""
    strength = float(np.clip(strength, 0.0, 1.0))
    balanced = compute_sample_weight(class_weight="balanced", y=y_cls)
    return 1.0 + strength * (balanced - 1.0)


def configure_active_features(drop_features: list[str]) -> list[str]:
    global ACTIVE_FEATURE_COLUMNS
    drop_set = {feature.strip() for feature in drop_features if feature.strip()}
    unknown = sorted([feature for feature in drop_set if feature not in FEATURE_COLUMNS])
    if unknown:
        raise RuntimeError(f"Unknown features in --drop-features: {unknown}")
    ACTIVE_FEATURE_COLUMNS = [feature for feature in FEATURE_COLUMNS if feature not in drop_set]
    if not ACTIVE_FEATURE_COLUMNS:
        raise RuntimeError("Active feature set is empty after dropping features")
    return ACTIVE_FEATURE_COLUMNS


def load_feature_frame(
    cleaned_csv: Path,
    label_mode: str = "fixed",
    k: float = fc.DEFAULT_K,
    fixed_threshold: float = fc.THRESHOLD,
    label_round_trip_cost: float = fc.DEFAULT_LABEL_ROUND_TRIP_COST,
    label_min_edge: float = fc.DEFAULT_LABEL_MIN_EDGE,
    respect_existing_labels: bool = False,
) -> pd.DataFrame:
    # Use the feature_calculate module if available to ensure parity.
    # Allow using a processed features CSV (already contains FEATURE_COLUMNS + label)
    cleaned = pd.read_csv(cleaned_csv)
    processed_cols_present = all([c in cleaned.columns for c in FEATURE_COLUMNS + ["label"]])
    if processed_cols_present:
        frame = cleaned.copy()
        if ("future_return" in frame.columns) and (not respect_existing_labels):
            frame = fc.build_labels_from_future_return(
                frame,
                label_mode=label_mode,
                fixed_threshold=fixed_threshold,
                k=k,
                label_round_trip_cost=label_round_trip_cost,
                label_min_edge=label_min_edge,
            )
    else:
        src = Path(__file__).resolve().parents[1] / "src"
        import sys

        sys.path.insert(0, str(src))
        try:
            cleaned = pd.read_csv(cleaned_csv)
            # Basic cleaned-CSV sanity checks
            for col in ["timestamp", "open", "high", "low", "close", "volume"]:
                if col not in cleaned.columns:
                    raise RuntimeError(f"Cleaned CSV missing required column: {col}")
            if cleaned["timestamp"].duplicated().any():
                raise RuntimeError("Cleaned CSV contains duplicate timestamps")
            if not (cleaned["timestamp"].is_monotonic_increasing):
                raise RuntimeError("Cleaned CSV timestamps are not monotonically increasing")

            frame = fc.add_features(cleaned)
            frame = fc.add_label(
                frame,
                label_mode=label_mode,
                fixed_threshold=fixed_threshold,
                k=k,
                label_round_trip_cost=label_round_trip_cost,
                label_min_edge=label_min_edge,
            )
        finally:
            sys.path.pop(0)

    # keep rows where all features and future_return exist
    # ensure FEATURE_COLUMNS are in sync with feature_calculate
    try:
        fc_cols = list(fc.FEATURE_COLUMNS)
        if fc_cols != FEATURE_COLUMNS:
            raise RuntimeError("FEATURE_COLUMNS mismatch between train script and feature_calculate.py")
    except Exception:
        # if fc doesn't expose FEATURE_COLUMNS, skip this strict check
        pass

    needed = ACTIVE_FEATURE_COLUMNS + ["future_return", "label", "timestamp"]
    missing = [c for c in needed if c not in frame.columns]
    if missing:
        # allow missing timestamp and future_return for processed feature CSVs
        minimal_missing = [c for c in missing if c not in ("timestamp", "future_return")]
        if minimal_missing:
            raise RuntimeError(f"Missing required columns in feature frame: {minimal_missing}")

    # Drop warmup rows (first 200) to remove indicator warmup effects
    if len(frame) > 200:
        frame = frame.iloc[200:].reset_index(drop=True)

    # Drop rows with NaNs in the available needed columns
    drop_subset = [c for c in needed if c in frame.columns]
    frame = frame.dropna(subset=drop_subset).reset_index(drop=True)

    # Post-feature sanity checks
    if not ((frame["rsi_14"] >= 0) & (frame["rsi_14"] <= 100)).all():
        raise RuntimeError("RSI values out of 0-100 range")
    if not ((frame["adx"] >= 0) & (frame["adx"] <= 100)).all():
        raise RuntimeError("ADX values out of 0-100 range")

    return frame


def build_models(
    frame: pd.DataFrame,
    class_weight_strength: float = 1.0,
    hgb_params: dict | None = None,
):
    X = frame[ACTIVE_FEATURE_COLUMNS].astype(float)
    y_cls = frame["label"].map({"DOWN": 0, "STEADY": 1, "UP": 2}).astype(int)
    y_reg = frame["future_return"].astype(float)
    cls_weights = build_partial_class_weights(y_cls, class_weight_strength)

    try:
        from xgboost import XGBClassifier, XGBRegressor

        cls_model = XGBClassifier(n_estimators=200, use_label_encoder=False, eval_metric="mlogloss")
        reg_model = XGBRegressor(n_estimators=200)
    except Exception:
        # fallback to scikit-learn
        from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor

        params = {"max_iter": 200}
        if hgb_params:
            params.update(hgb_params)
        cls_model = HistGradientBoostingClassifier(**params)
        reg_model = HistGradientBoostingRegressor(max_iter=200)

    print("Training classifier on provided training window...")
    cls_model.fit(X, y_cls, sample_weight=cls_weights)
    print("Training regressor on provided training window...")
    reg_model.fit(X, y_reg)
    return cls_model, reg_model


def walk_forward_eval(
    frame: pd.DataFrame,
    initial_train_days: int = 365,
    val_days: int = 30,
    holdout_days: int = 60,
    class_weight_strength: float = 1.0,
    hgb_params: dict | None = None,
):
    import pandas as pd
    from sklearn.metrics import accuracy_score, f1_score, confusion_matrix, mean_absolute_error, mean_squared_error

    # convert timestamp to datetime
    ts = pd.to_datetime(frame["timestamp"], unit="ms", utc=True)
    frame = frame.copy()
    frame["ts"] = ts

    # holdout split
    holdout_cut = frame["ts"].max() - pd.Timedelta(days=holdout_days)
    trainval = frame[frame["ts"] <= holdout_cut].reset_index(drop=True)
    holdout = frame[frame["ts"] > holdout_cut].reset_index(drop=True)

    print(f"Total rows: {len(frame):,}, train/val: {len(trainval):,}, holdout: {len(holdout):,}")

    # initial windows
    train_start = trainval["ts"].min()
    train_end = train_start + pd.Timedelta(days=initial_train_days)

    folds = []
    while train_end + pd.Timedelta(days=val_days) <= trainval["ts"].max():
        val_start = train_end + pd.Timedelta(seconds=1)
        val_end = train_end + pd.Timedelta(days=val_days)

        train_window = trainval[(trainval["ts"] >= train_start) & (trainval["ts"] <= train_end)]
        val_window = trainval[(trainval["ts"] > train_end) & (trainval["ts"] <= val_end)]

        if len(train_window) < 50 or len(val_window) < 10:
            break

        # prepare X/y
        X_train = train_window[ACTIVE_FEATURE_COLUMNS].astype(float)
        y_train_cls = train_window["label"].map({"DOWN": 0, "STEADY": 1, "UP": 2}).astype(int)
        y_train_reg = train_window["future_return"].astype(float)
        cls_weights = build_partial_class_weights(y_train_cls, class_weight_strength)

        X_val = val_window[ACTIVE_FEATURE_COLUMNS].astype(float)
        y_val_cls = val_window["label"].map({"DOWN": 0, "STEADY": 1, "UP": 2}).astype(int)
        y_val_reg = val_window["future_return"].astype(float)

        # build models for this fold
        try:
            from xgboost import XGBClassifier, XGBRegressor

            cls = XGBClassifier(n_estimators=200, use_label_encoder=False, eval_metric="mlogloss")
            reg = XGBRegressor(n_estimators=200)
        except Exception:
            from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor

            params = {"max_iter": 200}
            if hgb_params:
                params.update(hgb_params)
            cls = HistGradientBoostingClassifier(**params)
            reg = HistGradientBoostingRegressor(max_iter=200)

        cls.fit(X_train, y_train_cls, sample_weight=cls_weights)
        reg.fit(X_train, y_train_reg)

        preds_cls = cls.predict(X_val)
        probs = None
        try:
            probs = cls.predict_proba(X_val)
        except Exception:
            probs = None

        preds_reg = reg.predict(X_val)

        cls_acc = accuracy_score(y_val_cls, preds_cls)
        cls_f1 = f1_score(y_val_cls, preds_cls, average="macro")
        cls_cm = confusion_matrix(y_val_cls, preds_cls)

        reg_mae = mean_absolute_error(y_val_reg, preds_reg)
        reg_rmse = float(np.sqrt(mean_squared_error(y_val_reg, preds_reg)))

        fold = {
            "train_start": str(train_window["ts"].min()),
            "train_end": str(train_window["ts"].max()),
            "val_start": str(val_window["ts"].min()),
            "val_end": str(val_window["ts"].max()),
            "cls_acc": float(cls_acc),
            "cls_f1": float(cls_f1),
            "cls_confusion": cls_cm.tolist(),
            "reg_mae": float(reg_mae),
            "reg_rmse": float(reg_rmse),
        }
        print(f"Fold {len(folds)+1}: cls_acc={cls_acc:.4f} f1={cls_f1:.4f} reg_mae={reg_mae:.6f} reg_rmse={reg_rmse:.6f}")
        folds.append(fold)

        # expand training window (expanding-window strategy)
        train_end = val_end

    return folds, holdout


def save_models(cls, reg, out_dir: Path):
    out_dir.mkdir(parents=True, exist_ok=True)
    cls_path = out_dir / "classifier.joblib"
    reg_path = out_dir / "regressor.joblib"
    joblib.dump(cls, cls_path)
    joblib.dump(reg, reg_path)
    print(f"Saved classifier -> {cls_path}")
    print(f"Saved regressor  -> {reg_path}")


def save_versioned_model(cls, reg, out_dir: Path, metadata: dict):
    out_dir.mkdir(parents=True, exist_ok=True)
    import time, json

    ts = int(time.time())
    prefix = out_dir / f"model_{ts}"
    prefix.mkdir(parents=True, exist_ok=True)
    joblib.dump(cls, prefix / "classifier.joblib")
    joblib.dump(reg, prefix / "regressor.joblib")
    with open(prefix / "metadata.json", "w", encoding="utf8") as fh:
        json.dump(metadata, fh, indent=2)
    print(f"Saved versioned models to {prefix}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--cleaned",
        type=Path,
        default=DEFAULT_PROCESSED_DENSE_CSV,
        help="Path to input CSV (defaults to dense processed training CSV)",
    )
    parser.add_argument("--output", type=Path, default=Path("../models"), help="Output directory for models")
    parser.add_argument("--initial-train-days", type=int, default=365)
    parser.add_argument("--val-days", type=int, default=30)
    parser.add_argument("--holdout-days", type=int, default=60)
    parser.add_argument(
        "--label-mode",
        choices=["fixed", "atr_scaled", "cost_aware", "outcome_target_stop"],
        default="fixed",
    )
    parser.add_argument("--k", type=float, default=fc.DEFAULT_K)
    parser.add_argument("--fixed-threshold", type=float, default=fc.THRESHOLD)
    parser.add_argument("--label-round-trip-cost", type=float, default=fc.DEFAULT_LABEL_ROUND_TRIP_COST)
    parser.add_argument("--label-min-edge", type=float, default=fc.DEFAULT_LABEL_MIN_EDGE)
    parser.add_argument(
        "--respect-existing-labels",
        action="store_true",
        help="Use label column from input CSV as-is (do not relabel from future_return)",
    )
    parser.add_argument(
        "--class-weight-strength",
        type=float,
        default=1.0,
        help="0.0=no class weighting, 1.0=full balanced class weighting",
    )
    parser.add_argument(
        "--drop-features",
        type=str,
        default="",
        help="Comma-separated feature names to drop from training/evaluation",
    )
    parser.add_argument("--hgb-max-leaf-nodes", type=int, default=None)
    parser.add_argument("--hgb-learning-rate", type=float, default=None)
    parser.add_argument("--hgb-max-iter", type=int, default=None)
    parser.add_argument("--hgb-min-samples-leaf", type=int, default=None)
    parser.add_argument("--hgb-l2-regularization", type=float, default=None)
    args = parser.parse_args()

    dropped_features = [part.strip() for part in args.drop_features.split(",") if part.strip()]
    active_features = configure_active_features(dropped_features)

    hgb_params = {}
    if args.hgb_max_leaf_nodes is not None:
        hgb_params["max_leaf_nodes"] = args.hgb_max_leaf_nodes
    if args.hgb_learning_rate is not None:
        hgb_params["learning_rate"] = args.hgb_learning_rate
    if args.hgb_max_iter is not None:
        hgb_params["max_iter"] = args.hgb_max_iter
    if args.hgb_min_samples_leaf is not None:
        hgb_params["min_samples_leaf"] = args.hgb_min_samples_leaf
    if args.hgb_l2_regularization is not None:
        hgb_params["l2_regularization"] = args.hgb_l2_regularization

    frame = load_feature_frame(
        args.cleaned,
        label_mode=args.label_mode,
        k=args.k,
        fixed_threshold=args.fixed_threshold,
        label_round_trip_cost=args.label_round_trip_cost,
        label_min_edge=args.label_min_edge,
        respect_existing_labels=args.respect_existing_labels,
    )
    print(f"Loaded feature frame with {len(frame):,} rows")
    print(
        f"Labeling config: mode={args.label_mode}, "
        f"k={args.k:.4f}, fixed_threshold={args.fixed_threshold:.6f}, "
        f"round_trip_cost={args.label_round_trip_cost:.6f}, min_edge={args.label_min_edge:.6f}"
    )
    print(f"Respect existing labels: {args.respect_existing_labels}")
    print(f"Class weighting strength: {float(np.clip(args.class_weight_strength, 0.0, 1.0)):.3f}")
    if dropped_features:
        print(f"Dropped features: {', '.join(dropped_features)}")
    print(f"Active feature count: {len(active_features)}")
    if hgb_params:
        print(f"HGB params override: {hgb_params}")

    # Print class balance
    y_cls = frame["label"].value_counts(normalize=True)
    print("Class distribution (proportions):")
    print(y_cls.to_string())

    # Walk-forward evaluation (fold metrics) and holdout split if timestamps exist
    import json

    if ("timestamp" in frame.columns) and ("future_return" in frame.columns):
        folds, holdout = walk_forward_eval(
            frame,
            initial_train_days=args.initial_train_days,
            val_days=args.val_days,
            holdout_days=args.holdout_days,
            class_weight_strength=args.class_weight_strength,
            hgb_params=hgb_params,
        )

        # Save fold metrics
        metrics_path = args.output / "fold_metrics.json"
        args.output.mkdir(parents=True, exist_ok=True)
        with open(metrics_path, "w", encoding="utf8") as fh:
            json.dump({"folds": folds, "holdout_rows": len(holdout)}, fh, indent=2)
        print(f"Saved fold metrics to {metrics_path}")

        # Train final models on trainval (exclude holdout)
        ts = pd.to_datetime(frame["timestamp"], unit="ms", utc=True)
        holdout_cut = ts.max() - pd.Timedelta(days=args.holdout_days)
        trainval = frame[ts <= holdout_cut].reset_index(drop=True)

        print(f"Training final models on {len(trainval):,} rows (excluding holdout)")
        final_cls, final_reg = build_models(
            trainval,
            class_weight_strength=args.class_weight_strength,
            hgb_params=hgb_params,
        )

        # Save a versioned model with metadata
        metadata = {
            "train_rows": len(trainval),
            "total_rows": len(frame),
            "fold_count": len(folds),
            "label_mode": args.label_mode,
            "k": args.k,
            "fixed_threshold": args.fixed_threshold,
            "label_round_trip_cost": args.label_round_trip_cost,
            "label_min_edge": args.label_min_edge,
            "respect_existing_labels": bool(args.respect_existing_labels),
            "class_weight_strength": float(np.clip(args.class_weight_strength, 0.0, 1.0)),
            "active_features": active_features,
            "dropped_features": dropped_features,
            "hgb_params": hgb_params,
        }
        save_versioned_model(final_cls, final_reg, args.output, metadata)
    else:
        print("No timestamp/future_return columns found — skipping walk-forward. Training on full provided frame.")
        # If future_return missing, attempt to compute it from any available raw OHLCV cleaned CSV in the repo
        if "future_return" not in frame.columns:
            print("future_return column missing — attempting to compute from raw OHLCV file")
            raw_candidates = list(Path.cwd().rglob("btcusdt_1h_cleaned.csv"))
            if raw_candidates:
                raw_path = raw_candidates[0]
                print(f"Found raw cleaned file: {raw_path}")
                raw = pd.read_csv(raw_path)
                if "close" not in raw.columns:
                    raise RuntimeError("Found raw file but it lacks 'close' column")
                raw["future_return"] = raw["close"].shift(-1) / raw["close"] - 1
                if len(raw) == len(frame):
                    frame["future_return"] = raw["future_return"].values
                    print("Computed future_return and merged into feature frame")
                else:
                    # try aligning by timestamp if present in either
                    if "timestamp" in raw.columns and "timestamp" in frame.columns:
                        merged = frame.merge(raw[["timestamp", "future_return"]], on="timestamp", how="left")
                        if merged["future_return"].isna().any():
                            raise RuntimeError("Could not align future_return by timestamp; merged contains NaNs")
                        frame = merged
                    else:
                        # fallback: if raw is longer, assume processed frame is a prefix and align by taking the first
                        # len(frame) entries from raw. This is a best-effort heuristic when exact alignment metadata
                        # (timestamp) is not available.
                        if len(raw) > len(frame):
                            frame["future_return"] = raw["future_return"].iloc[: len(frame)].values
                            print("Aligned future_return by taking prefix of raw future_return (best-effort)")
                        else:
                            raise RuntimeError("Raw cleaned file length differs from processed features; cannot compute future_return automatically")
            else:
                raise RuntimeError("future_return missing and no raw OHLCV file found to compute it")

        final_cls, final_reg = build_models(
            frame,
            class_weight_strength=args.class_weight_strength,
            hgb_params=hgb_params,
        )
        metadata = {
            "train_rows": len(frame),
            "total_rows": len(frame),
            "fold_count": 0,
            "label_mode": args.label_mode,
            "k": args.k,
            "fixed_threshold": args.fixed_threshold,
            "label_round_trip_cost": args.label_round_trip_cost,
            "label_min_edge": args.label_min_edge,
            "respect_existing_labels": bool(args.respect_existing_labels),
            "class_weight_strength": float(np.clip(args.class_weight_strength, 0.0, 1.0)),
            "active_features": active_features,
            "dropped_features": dropped_features,
            "hgb_params": hgb_params,
        }
        save_versioned_model(final_cls, final_reg, args.output, metadata)


if __name__ == "__main__":
    main()
