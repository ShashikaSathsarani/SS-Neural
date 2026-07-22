"""Walk-forward binary direction model after removing tiny-move bars."""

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
DEFAULT_OUTPUT = Path(__file__).resolve().parents[1] / "models" / "binary_walk_forward"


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


def _load_binary_frame(
    path: Path,
    label_mode: str,
    k: float,
    fixed_threshold: float,
    label_round_trip_cost: float,
    label_min_edge: float,
) -> pd.DataFrame:
    frame = pd.read_csv(path)
    required = ["timestamp", "future_return", "atr_normalized", *FEATURE_COLUMNS]
    missing = [c for c in required if c not in frame.columns]
    if missing:
        raise ValueError(f"Input CSV missing required columns: {missing}")

    out = frame.copy()
    for col in required:
        out[col] = pd.to_numeric(out[col], errors="coerce")
    out = out.dropna(subset=required).sort_values("timestamp").reset_index(drop=True)

    threshold = _threshold_series(
        out,
        label_mode=label_mode,
        k=k,
        fixed_threshold=fixed_threshold,
        label_round_trip_cost=label_round_trip_cost,
        label_min_edge=label_min_edge,
    )
    mask = (out["future_return"] > threshold) | (out["future_return"] < -threshold)
    out = out[mask].reset_index(drop=True)
    out["target"] = np.where(out["future_return"] > 0, 1, 0)
    return out


def _fit_classifier(X: pd.DataFrame, y: pd.Series, max_iter: int, learning_rate: float, max_leaf_nodes: int):
    weights = compute_sample_weight(class_weight="balanced", y=y)
    clf = HistGradientBoostingClassifier(
        max_iter=int(max_iter),
        learning_rate=float(learning_rate),
        max_leaf_nodes=int(max_leaf_nodes),
    )
    clf.fit(X, y, sample_weight=weights)
    return clf


def main() -> None:
    parser = argparse.ArgumentParser(description="Walk-forward binary UP/DOWN model.")
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--holdout-days", type=int, default=60)
    parser.add_argument("--initial-train-days", type=int, default=365)
    parser.add_argument("--val-days", type=int, default=30)
    parser.add_argument("--label-mode", choices=["fixed", "atr_scaled", "cost_aware"], default="cost_aware")
    parser.add_argument("--k", type=float, default=0.24)
    parser.add_argument("--fixed-threshold", type=float, default=0.003)
    parser.add_argument("--label-round-trip-cost", type=float, default=0.0012)
    parser.add_argument("--label-min-edge", type=float, default=0.0003)
    parser.add_argument("--max-iter", type=int, default=300)
    parser.add_argument("--learning-rate", type=float, default=0.05)
    parser.add_argument("--max-leaf-nodes", type=int, default=63)
    args = parser.parse_args()

    frame = _load_binary_frame(
        args.input,
        label_mode=args.label_mode,
        k=args.k,
        fixed_threshold=args.fixed_threshold,
        label_round_trip_cost=args.label_round_trip_cost,
        label_min_edge=args.label_min_edge,
    )
    if frame.empty:
        raise ValueError("Binary frame is empty after filtering")

    frame = frame.copy()
    frame["ts"] = pd.to_datetime(frame["timestamp"], unit="ms", utc=True)
    holdout_cut = frame["ts"].max() - pd.Timedelta(days=int(args.holdout_days))
    trainval = frame[frame["ts"] <= holdout_cut].reset_index(drop=True)
    holdout = frame[frame["ts"] > holdout_cut].reset_index(drop=True)
    if trainval.empty or holdout.empty:
        raise ValueError("Trainval or holdout is empty")

    folds = []
    train_start = trainval["ts"].min()
    train_end = train_start + pd.Timedelta(days=int(args.initial_train_days))

    while train_end + pd.Timedelta(days=int(args.val_days)) <= trainval["ts"].max():
        val_end = train_end + pd.Timedelta(days=int(args.val_days))
        train_window = trainval[(trainval["ts"] >= train_start) & (trainval["ts"] <= train_end)]
        val_window = trainval[(trainval["ts"] > train_end) & (trainval["ts"] <= val_end)]
        if len(train_window) < 100 or len(val_window) < 30:
            break

        X_train = train_window[FEATURE_COLUMNS].astype(float)
        y_train = train_window["target"].astype(int)
        X_val = val_window[FEATURE_COLUMNS].astype(float)
        y_val = val_window["target"].astype(int)

        clf = _fit_classifier(X_train, y_train, args.max_iter, args.learning_rate, args.max_leaf_nodes)
        preds = clf.predict(X_val)

        fold = {
            "train_start": str(train_window["ts"].min()),
            "train_end": str(train_window["ts"].max()),
            "val_start": str(val_window["ts"].min()),
            "val_end": str(val_window["ts"].max()),
            "train_rows": int(len(train_window)),
            "val_rows": int(len(val_window)),
            "accuracy": float(accuracy_score(y_val, preds)),
            "f1_binary": float(f1_score(y_val, preds, average="binary")),
            "confusion_matrix": confusion_matrix(y_val, preds, labels=[0, 1]).tolist(),
        }
        folds.append(fold)
        print(
            f"Fold {len(folds)}: acc={fold['accuracy']:.4f} f1={fold['f1_binary']:.4f} "
            f"train_rows={fold['train_rows']} val_rows={fold['val_rows']}"
        )
        train_end = val_end

    X_trainval = trainval[FEATURE_COLUMNS].astype(float)
    y_trainval = trainval["target"].astype(int)
    X_holdout = holdout[FEATURE_COLUMNS].astype(float)
    y_holdout = holdout["target"].astype(int)

    final_clf = _fit_classifier(X_trainval, y_trainval, args.max_iter, args.learning_rate, args.max_leaf_nodes)
    holdout_preds = final_clf.predict(X_holdout)

    report = {
        "input": str(args.input),
        "label_mode": args.label_mode,
        "k": float(args.k),
        "fixed_threshold": float(args.fixed_threshold),
        "label_round_trip_cost": float(args.label_round_trip_cost),
        "label_min_edge": float(args.label_min_edge),
        "initial_train_days": int(args.initial_train_days),
        "val_days": int(args.val_days),
        "holdout_days": int(args.holdout_days),
        "total_rows": int(len(frame)),
        "trainval_rows": int(len(trainval)),
        "holdout_rows": int(len(holdout)),
        "fold_count": int(len(folds)),
        "fold_accuracy_mean": float(np.mean([fold["accuracy"] for fold in folds])) if folds else None,
        "fold_accuracy_std": float(np.std([fold["accuracy"] for fold in folds], ddof=0)) if folds else None,
        "fold_f1_mean": float(np.mean([fold["f1_binary"] for fold in folds])) if folds else None,
        "fold_f1_std": float(np.std([fold["f1_binary"] for fold in folds], ddof=0)) if folds else None,
        "holdout_accuracy": float(accuracy_score(y_holdout, holdout_preds)),
        "holdout_f1_binary": float(f1_score(y_holdout, holdout_preds, average="binary")),
        "holdout_confusion_matrix": confusion_matrix(y_holdout, holdout_preds, labels=[0, 1]).tolist(),
        "folds": folds,
    }

    args.output_dir.mkdir(parents=True, exist_ok=True)
    joblib_path = args.output_dir / "binary_walk_forward_classifier.joblib"
    report_path = args.output_dir / "binary_walk_forward_report.json"
    joblib.dump(final_clf, joblib_path)
    report_path.write_text(json.dumps(report, indent=2), encoding="utf8")

    print(f"Saved binary walk-forward model to {joblib_path}")
    print(f"Saved binary walk-forward report to {report_path}")
    print(f"Fold f1 mean: {report['fold_f1_mean']:.6f}" if report["fold_f1_mean"] is not None else "Fold f1 mean: None")
    print(f"Holdout f1 binary: {report['holdout_f1_binary']:.6f}")


if __name__ == "__main__":
    main()
