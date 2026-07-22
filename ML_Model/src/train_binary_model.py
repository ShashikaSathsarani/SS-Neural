"""Train binary direction model (UP vs DOWN) after removing tiny-move bars."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score
from sklearn.utils.class_weight import compute_sample_weight

from feature_calculate import FEATURE_COLUMNS


DEFAULT_INPUT = Path(__file__).resolve().parents[1] / "data" / "processed" / "btcusdt_1h_features_cleaned_labeled_dense.csv"
DEFAULT_OUTPUT_DIR = Path(__file__).resolve().parents[1] / "models" / "binary"


def _threshold_series(
    frame: pd.DataFrame,
    label_mode: str,
    k: float,
    fixed_threshold: float,
    label_round_trip_cost: float,
    label_min_edge: float,
) -> pd.Series:
    if label_mode == "fixed":
        return pd.Series(float(fixed_threshold), index=frame.index, dtype=float)
    if label_mode == "atr_scaled":
        return float(k) * frame["atr_normalized"].abs()
    if label_mode == "cost_aware":
        atr_component = float(k) * frame["atr_normalized"].abs()
        base_component = pd.Series(float(fixed_threshold), index=frame.index, dtype=float)
        cost_component = pd.Series(
            max(0.0, float(label_round_trip_cost) + float(label_min_edge)),
            index=frame.index,
            dtype=float,
        )
        return pd.concat([atr_component, base_component, cost_component], axis=1).max(axis=1)
    raise ValueError(f"Unsupported label mode: {label_mode}")


def _load_frame(path: Path) -> pd.DataFrame:
    frame = pd.read_csv(path)
    required = ["timestamp", "future_return", "atr_normalized", *FEATURE_COLUMNS]
    missing = [c for c in required if c not in frame.columns]
    if missing:
        raise ValueError(f"Input CSV missing required columns: {missing}")

    out = frame.copy()
    for col in required:
        out[col] = pd.to_numeric(out[col], errors="coerce")

    out = out.dropna(subset=required).sort_values("timestamp").reset_index(drop=True)
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description="Train binary UP/DOWN model after removing tiny-move bars.")
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--holdout-days", type=int, default=60)
    parser.add_argument("--label-mode", choices=["fixed", "atr_scaled", "cost_aware"], default="cost_aware")
    parser.add_argument("--k", type=float, default=0.24)
    parser.add_argument("--fixed-threshold", type=float, default=0.003)
    parser.add_argument("--label-round-trip-cost", type=float, default=0.0012)
    parser.add_argument("--label-min-edge", type=float, default=0.0003)
    parser.add_argument("--max-iter", type=int, default=300)
    parser.add_argument("--learning-rate", type=float, default=0.05)
    parser.add_argument("--max-leaf-nodes", type=int, default=63)
    args = parser.parse_args()

    frame = _load_frame(args.input)
    ts = pd.to_datetime(frame["timestamp"], unit="ms", utc=True)
    holdout_cut = ts.max() - pd.Timedelta(days=int(args.holdout_days))

    threshold = _threshold_series(
        frame,
        label_mode=args.label_mode,
        k=args.k,
        fixed_threshold=args.fixed_threshold,
        label_round_trip_cost=args.label_round_trip_cost,
        label_min_edge=args.label_min_edge,
    )

    is_up = frame["future_return"] > threshold
    is_down = frame["future_return"] < -threshold
    binary = frame[is_up | is_down].copy()
    binary["target"] = np.where(binary["future_return"] > 0, 1, 0)

    binary_ts = pd.to_datetime(binary["timestamp"], unit="ms", utc=True)
    train = binary[binary_ts <= holdout_cut].reset_index(drop=True)
    holdout = binary[binary_ts > holdout_cut].reset_index(drop=True)

    if train.empty or holdout.empty:
        raise ValueError("Binary split produced empty train or holdout set")

    X_train = train[FEATURE_COLUMNS].astype(float)
    y_train = train["target"].astype(int)
    X_hold = holdout[FEATURE_COLUMNS].astype(float)
    y_hold = holdout["target"].astype(int)

    weights = compute_sample_weight(class_weight="balanced", y=y_train)

    clf = HistGradientBoostingClassifier(
        max_iter=int(args.max_iter),
        learning_rate=float(args.learning_rate),
        max_leaf_nodes=int(args.max_leaf_nodes),
    )
    clf.fit(X_train, y_train, sample_weight=weights)

    preds = clf.predict(X_hold)
    probs = clf.predict_proba(X_hold)

    acc = float(accuracy_score(y_hold, preds))
    f1 = float(f1_score(y_hold, preds, average="binary"))
    cm = confusion_matrix(y_hold, preds, labels=[0, 1]).tolist()

    report = {
        "input": str(args.input),
        "label_mode": args.label_mode,
        "k": float(args.k),
        "fixed_threshold": float(args.fixed_threshold),
        "label_round_trip_cost": float(args.label_round_trip_cost),
        "label_min_edge": float(args.label_min_edge),
        "holdout_days": int(args.holdout_days),
        "train_rows": int(len(train)),
        "holdout_rows": int(len(holdout)),
        "accuracy": acc,
        "f1_binary": f1,
        "confusion_matrix": cm,
        "avg_pred_prob_up": float(np.mean(probs[:, 1])),
    }

    args.output_dir.mkdir(parents=True, exist_ok=True)
    model_path = args.output_dir / "binary_classifier.joblib"
    report_path = args.output_dir / "binary_evaluation.json"
    joblib.dump(clf, model_path)
    report_path.write_text(json.dumps(report, indent=2), encoding="utf8")

    print(f"Saved binary classifier to {model_path}")
    print(f"Saved binary report to {report_path}")
    print(f"Train rows: {len(train)}")
    print(f"Holdout rows: {len(holdout)}")
    print(f"Accuracy: {acc:.6f}")
    print(f"F1 binary: {f1:.6f}")
    print("Confusion matrix [DOWN, UP]:")
    for row in cm:
        print(row)


if __name__ == "__main__":
    main()
