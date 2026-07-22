"""Hyperparameter sweep for the BTC direction classifier.

This script is tailored for the dropped-feature model setup and reuses the
same chronological walk-forward structure as train_models.py.

Typical usage:
  python sweep_hyperparams.py --cleaned ../data/processed/btcusdt_1h_features_cleaned_labeled_dense.csv \
      --k 0.24 --class-weight-strength 1.0 --drop-features "price_vs_vwap,adx" \
      --pass coarse --output ../models/sweep_coarse_drop_k024.csv
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import f1_score

import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from train_models import (  # noqa: E402
    ACTIVE_FEATURE_COLUMNS,
    build_partial_class_weights,
    configure_active_features,
    load_feature_frame,
)


COARSE_GRID = [
    {"max_leaf_nodes": 15, "learning_rate": 0.05, "max_iter": 200},
    {"max_leaf_nodes": 31, "learning_rate": 0.05, "max_iter": 200},
    {"max_leaf_nodes": 63, "learning_rate": 0.05, "max_iter": 200},
    {"max_leaf_nodes": 31, "learning_rate": 0.01, "max_iter": 300},
    {"max_leaf_nodes": 31, "learning_rate": 0.1, "max_iter": 150},
]

FIXED_FROM_COARSE_WINNER = {
    "max_leaf_nodes": 31,
    "learning_rate": 0.01,
    "max_iter": 300,
}

FINE_GRID = [
    {"min_samples_leaf": 10, "l2_regularization": 0.0},
    {"min_samples_leaf": 20, "l2_regularization": 0.0},
    {"min_samples_leaf": 50, "l2_regularization": 0.1},
    {"min_samples_leaf": 20, "l2_regularization": 1.0},
    {"min_samples_leaf": 50, "l2_regularization": 1.0},
]


LABEL_TO_INT = {"DOWN": 0, "STEADY": 1, "UP": 2}


def _walk_forward_eval_params(
    frame: pd.DataFrame,
    model_params: dict,
    class_weight_strength: float,
    initial_train_days: int = 365,
    val_days: int = 30,
    holdout_days: int = 60,
) -> dict:
    """Date-based expanding-window walk-forward, aligned with train_models.py."""
    ts = pd.to_datetime(frame["timestamp"], unit="ms", utc=True)
    df = frame.copy()
    df["ts"] = ts

    holdout_cut = df["ts"].max() - pd.Timedelta(days=holdout_days)
    trainval = df[df["ts"] <= holdout_cut].reset_index(drop=True)

    train_start = trainval["ts"].min()
    train_end = train_start + pd.Timedelta(days=initial_train_days)

    fold_f1_scores: list[float] = []

    while train_end + pd.Timedelta(days=val_days) <= trainval["ts"].max():
        val_end = train_end + pd.Timedelta(days=val_days)
        train_window = trainval[(trainval["ts"] >= train_start) & (trainval["ts"] <= train_end)]
        val_window = trainval[(trainval["ts"] > train_end) & (trainval["ts"] <= val_end)]

        if len(train_window) < 50 or len(val_window) < 10:
            break

        X_train = train_window[ACTIVE_FEATURE_COLUMNS].astype(float)
        y_train = train_window["label"].map(LABEL_TO_INT).astype(int)
        X_val = val_window[ACTIVE_FEATURE_COLUMNS].astype(float)
        y_val = val_window["label"].map(LABEL_TO_INT).astype(int)

        weights = build_partial_class_weights(y_train, class_weight_strength)
        model = HistGradientBoostingClassifier(**model_params)
        model.fit(X_train, y_train, sample_weight=weights)

        preds = model.predict(X_val)
        fold_f1_scores.append(float(f1_score(y_val, preds, average="macro")))

        train_end = val_end

    if not fold_f1_scores:
        return {
            "fold_f1_scores": [],
            "f1_mean": float("nan"),
            "f1_std": float("nan"),
            "n_folds_run": 0,
        }

    return {
        "fold_f1_scores": fold_f1_scores,
        "f1_mean": float(np.mean(fold_f1_scores)),
        "f1_std": float(np.std(fold_f1_scores)),
        "n_folds_run": len(fold_f1_scores),
    }


def _run_sweep(
    frame: pd.DataFrame,
    class_weight_strength: float,
    grid: list[dict],
    initial_train_days: int,
    val_days: int,
    holdout_days: int,
) -> pd.DataFrame:
    rows = []
    for i, params in enumerate(grid):
        print(f"[{i + 1}/{len(grid)}] Evaluating params: {params}")
        result = _walk_forward_eval_params(
            frame=frame,
            model_params=params,
            class_weight_strength=class_weight_strength,
            initial_train_days=initial_train_days,
            val_days=val_days,
            holdout_days=holdout_days,
        )
        row = {
            **params,
            "f1_mean": result["f1_mean"],
            "f1_std": result["f1_std"],
            "n_folds_run": result["n_folds_run"],
            "fold_f1_scores": json.dumps(result["fold_f1_scores"]),
        }
        rows.append(row)
        print(
            f"    -> f1_mean={result['f1_mean']:.4f} "
            f"f1_std={result['f1_std']:.4f} folds={result['n_folds_run']}"
        )

    return pd.DataFrame(rows).sort_values("f1_mean", ascending=False).reset_index(drop=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cleaned", type=Path, required=True, help="Path to input processed CSV")
    parser.add_argument("--k", type=float, default=0.24, help="Locked atr_scaled k")
    parser.add_argument("--fixed-threshold", type=float, default=0.003)
    parser.add_argument("--class-weight-strength", type=float, default=1.0)
    parser.add_argument("--drop-features", type=str, default="price_vs_vwap,adx")
    parser.add_argument("--initial-train-days", type=int, default=365)
    parser.add_argument("--val-days", type=int, default=30)
    parser.add_argument("--holdout-days", type=int, default=60)
    parser.add_argument(
        "--pass",
        dest="pass_",
        choices=["coarse", "fine"],
        default="coarse",
        help="coarse: search max_leaf_nodes/learning_rate/max_iter; fine: search min_samples_leaf/l2_regularization",
    )
    parser.add_argument("--output", type=Path, default=Path("sweep_results.csv"))
    args = parser.parse_args()

    dropped_features = [part.strip() for part in args.drop_features.split(",") if part.strip()]
    active_features = configure_active_features(dropped_features)

    print("Loading and labeling data...")
    frame = load_feature_frame(
        cleaned_csv=args.cleaned,
        label_mode="atr_scaled",
        k=args.k,
        fixed_threshold=args.fixed_threshold,
    )
    print(f"Loaded {len(frame):,} rows")
    print(f"Class weight strength: {args.class_weight_strength}")
    print(f"Dropped features: {', '.join(dropped_features) if dropped_features else 'none'}")
    print(f"Active features ({len(active_features)}): {', '.join(active_features)}")
    print("Label balance:")
    print(frame["label"].value_counts(normalize=True).to_string())
    print()

    if args.pass_ == "coarse":
        grid = COARSE_GRID
    else:
        grid = [{**FIXED_FROM_COARSE_WINNER, **combo} for combo in FINE_GRID]

    results = _run_sweep(
        frame=frame,
        class_weight_strength=args.class_weight_strength,
        grid=grid,
        initial_train_days=args.initial_train_days,
        val_days=args.val_days,
        holdout_days=args.holdout_days,
    )

    print("\n=== Sweep Results (sorted by f1_mean) ===")
    print(results.to_string(index=False))

    args.output.parent.mkdir(parents=True, exist_ok=True)
    results.to_csv(args.output, index=False)
    print(f"\nSaved full results to {args.output}")

    if not results.empty:
        best = results.iloc[0].to_dict()
        print(f"\nBest by f1_mean: {best}")
        print(
            "Pick final settings by balancing high f1_mean with low f1_std, "
            "not by f1_mean alone."
        )


if __name__ == "__main__":
    main()
