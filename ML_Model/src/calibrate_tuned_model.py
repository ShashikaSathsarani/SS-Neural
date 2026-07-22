"""Calibrate probabilities for the tuned BTC direction model.

Workflow:
1) Build labels/features with locked config (k, dropped features, class weighting).
2) Keep last N days as final holdout (untouched for fitting/calibration).
3) From pre-holdout data, reserve last M days as calibration slice.
4) Train base model on earlier slice only, then calibrate on calibration slice.
5) Evaluate base vs calibrated model on final holdout and export reliability stats.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.calibration import CalibratedClassifierCV
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score

from train_models import (
    build_partial_class_weights,
    configure_active_features,
    load_feature_frame,
)


LABEL_TO_INT = {"DOWN": 0, "STEADY": 1, "UP": 2}
INT_TO_LABEL = {0: "DOWN", 1: "STEADY", 2: "UP"}

DEFAULT_INPUT = Path(__file__).resolve().parents[1] / "data" / "processed" / "btcusdt_1h_features_cleaned_labeled_dense.csv"
DEFAULT_OUTPUT_DIR = Path(__file__).resolve().parents[1] / "models" / "calibration_k024_drop_tuned"


def _bucket_confidence_reliability(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    y_prob: np.ndarray,
    bins: int = 10,
) -> list[dict]:
    confidence = np.max(y_prob, axis=1)
    correct = (y_pred == y_true).astype(int)

    edges = np.linspace(0.0, 1.0, bins + 1)
    rows = []
    for i in range(bins):
        lo = edges[i]
        hi = edges[i + 1]
        if i == bins - 1:
            mask = (confidence >= lo) & (confidence <= hi)
        else:
            mask = (confidence >= lo) & (confidence < hi)

        count = int(mask.sum())
        if count == 0:
            rows.append(
                {
                    "bin": i,
                    "range_low": float(lo),
                    "range_high": float(hi),
                    "count": 0,
                    "avg_confidence": None,
                    "accuracy": None,
                    "gap_abs": None,
                }
            )
            continue

        avg_conf = float(confidence[mask].mean())
        acc = float(correct[mask].mean())
        rows.append(
            {
                "bin": i,
                "range_low": float(lo),
                "range_high": float(hi),
                "count": count,
                "avg_confidence": avg_conf,
                "accuracy": acc,
                "gap_abs": float(abs(avg_conf - acc)),
            }
        )
    return rows


def _ece_from_buckets(buckets: list[dict]) -> float:
    total = sum(int(row["count"]) for row in buckets)
    if total == 0:
        return float("nan")
    ece = 0.0
    for row in buckets:
        if row["count"] == 0:
            continue
        ece += (row["count"] / total) * row["gap_abs"]
    return float(ece)


def _evaluate_model(model, X: pd.DataFrame, y: pd.Series) -> dict:
    pred = model.predict(X)
    prob = model.predict_proba(X)

    acc = float(accuracy_score(y, pred))
    f1 = float(f1_score(y, pred, average="macro"))
    cm = confusion_matrix(y, pred, labels=[0, 1, 2]).tolist()

    buckets = _bucket_confidence_reliability(y.to_numpy(), np.asarray(pred), np.asarray(prob), bins=10)
    ece = _ece_from_buckets(buckets)

    return {
        "accuracy": acc,
        "f1_macro": f1,
        "confusion_matrix": cm,
        "confidence_reliability_bins": buckets,
        "ece": ece,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Calibrate tuned model and compare reliability on holdout.")
    parser.add_argument("--cleaned", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--k", type=float, default=0.24)
    parser.add_argument("--fixed-threshold", type=float, default=0.003)
    parser.add_argument("--class-weight-strength", type=float, default=1.0)
    parser.add_argument("--drop-features", type=str, default="price_vs_vwap,adx")
    parser.add_argument("--holdout-days", type=int, default=60)
    parser.add_argument("--calibration-days", type=int, default=30)
    parser.add_argument("--method", choices=["isotonic", "sigmoid"], default="isotonic")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--hgb-max-leaf-nodes", type=int, default=31)
    parser.add_argument("--hgb-learning-rate", type=float, default=0.01)
    parser.add_argument("--hgb-max-iter", type=int, default=300)
    parser.add_argument("--hgb-min-samples-leaf", type=int, default=20)
    parser.add_argument("--hgb-l2-regularization", type=float, default=1.0)
    args = parser.parse_args()

    dropped_features = [item.strip() for item in args.drop_features.split(",") if item.strip()]
    active_features = configure_active_features(dropped_features)

    frame = load_feature_frame(
        cleaned_csv=args.cleaned,
        label_mode="atr_scaled",
        k=args.k,
        fixed_threshold=args.fixed_threshold,
    )
    ts = pd.to_datetime(frame["timestamp"], unit="ms", utc=True)

    holdout_cut = ts.max() - pd.Timedelta(days=args.holdout_days)
    trainval = frame[ts <= holdout_cut].reset_index(drop=True)
    holdout = frame[ts > holdout_cut].reset_index(drop=True)
    if holdout.empty:
        raise RuntimeError("Holdout is empty. Reduce --holdout-days.")

    trainval_ts = pd.to_datetime(trainval["timestamp"], unit="ms", utc=True)
    calib_cut = trainval_ts.max() - pd.Timedelta(days=args.calibration_days)
    train = trainval[trainval_ts <= calib_cut].reset_index(drop=True)
    calib = trainval[trainval_ts > calib_cut].reset_index(drop=True)
    if train.empty or calib.empty:
        raise RuntimeError("Train or calibration slice is empty. Reduce --calibration-days.")

    X_train = train[active_features].astype(float)
    y_train = train["label"].map(LABEL_TO_INT).astype(int)
    X_calib = calib[active_features].astype(float)
    y_calib = calib["label"].map(LABEL_TO_INT).astype(int)
    X_holdout = holdout[active_features].astype(float)
    y_holdout = holdout["label"].map(LABEL_TO_INT).astype(int)

    weights = build_partial_class_weights(y_train, args.class_weight_strength)

    hgb_params = {
        "max_leaf_nodes": args.hgb_max_leaf_nodes,
        "learning_rate": args.hgb_learning_rate,
        "max_iter": args.hgb_max_iter,
        "min_samples_leaf": args.hgb_min_samples_leaf,
        "l2_regularization": args.hgb_l2_regularization,
    }

    base_model = HistGradientBoostingClassifier(**hgb_params)
    base_model.fit(X_train, y_train, sample_weight=weights)

    # Newer sklearn versions use FrozenEstimator instead of cv='prefit'.
    calibrated_model = None
    try:
        from sklearn.frozen import FrozenEstimator

        calibrated_model = CalibratedClassifierCV(
            estimator=FrozenEstimator(base_model),
            method=args.method,
            cv=None,
        )
        calibrated_model.fit(X_calib, y_calib)
    except Exception:
        calibrated_model = CalibratedClassifierCV(estimator=base_model, method=args.method, cv=3)
        calibrated_model.fit(X_calib, y_calib)

    base_metrics = _evaluate_model(base_model, X_holdout, y_holdout)
    calib_metrics = _evaluate_model(calibrated_model, X_holdout, y_holdout)

    report = {
        "config": {
            "k": args.k,
            "fixed_threshold": args.fixed_threshold,
            "class_weight_strength": args.class_weight_strength,
            "drop_features": dropped_features,
            "active_features": active_features,
            "holdout_days": args.holdout_days,
            "calibration_days": args.calibration_days,
            "calibration_method": args.method,
            "hgb_params": hgb_params,
        },
        "split_sizes": {
            "train_rows": int(len(train)),
            "calibration_rows": int(len(calib)),
            "holdout_rows": int(len(holdout)),
        },
        "base_model_holdout": base_metrics,
        "calibrated_model_holdout": calib_metrics,
    }

    args.output_dir.mkdir(parents=True, exist_ok=True)
    out_path = args.output_dir / "calibration_report.json"
    out_path.write_text(json.dumps(report, indent=2), encoding="utf8")

    print(f"Saved calibration report to {out_path}")
    print("Base holdout:")
    print(f"  accuracy={base_metrics['accuracy']:.6f} f1_macro={base_metrics['f1_macro']:.6f} ece={base_metrics['ece']:.6f}")
    print("Calibrated holdout:")
    print(f"  accuracy={calib_metrics['accuracy']:.6f} f1_macro={calib_metrics['f1_macro']:.6f} ece={calib_metrics['ece']:.6f}")


if __name__ == "__main__":
    main()
