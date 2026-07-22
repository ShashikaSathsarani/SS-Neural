"""Evaluate a trained model and report confusion matrix and accuracy.

This script loads the latest versioned model from ML_Model/models/model_* by default,
applies the same chronological holdout logic, and reports classifier metrics.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import joblib
import pandas as pd
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score

from feature_calculate import (
    DEFAULT_K,
    DEFAULT_LABEL_MIN_EDGE,
    DEFAULT_LABEL_ROUND_TRIP_COST,
    FEATURE_COLUMNS,
    THRESHOLD,
    build_labels_from_future_return,
)

LABEL_TO_INT = {"DOWN": 0, "STEADY": 1, "UP": 2}
INT_TO_LABEL = {0: "DOWN", 1: "STEADY", 2: "UP"}


DEFAULT_INPUT = Path(__file__).resolve().parents[1] / "data" / "processed" / "btcusdt_1h_features_cleaned_labeled_dense.csv"
DEFAULT_MODELS_DIR = Path(__file__).resolve().parents[1] / "models"


def _find_latest_model_dir(models_dir: Path) -> Path:
    candidates = [p for p in models_dir.glob("model_*") if p.is_dir()]
    if not candidates:
        raise FileNotFoundError(f"No versioned model directories found under: {models_dir}")
    return max(candidates, key=lambda p: p.stat().st_mtime)


def _load_metadata(model_dir: Path) -> dict:
    metadata_path = model_dir / "metadata.json"
    if not metadata_path.exists():
        return {}
    try:
        return json.loads(metadata_path.read_text(encoding="utf8"))
    except Exception:
        return {}


def _load_input_frame(path: Path) -> pd.DataFrame:
    if not path.exists():
        raise FileNotFoundError(f"Input CSV not found: {path}")

    frame = pd.read_csv(path)
    required = ["timestamp", *FEATURE_COLUMNS, "label"]
    missing = [c for c in required if c not in frame.columns]
    if missing:
        raise ValueError(f"Input CSV missing required columns: {missing}")

    frame = frame.copy()
    frame["timestamp"] = pd.to_numeric(frame["timestamp"], errors="coerce")
    for col in FEATURE_COLUMNS:
        frame[col] = pd.to_numeric(frame[col], errors="coerce")
    frame["label"] = frame["label"].astype("string")

    frame = frame.dropna(subset=required).sort_values("timestamp").reset_index(drop=True)
    frame = frame[frame["label"].isin(LABEL_TO_INT)].reset_index(drop=True)
    if frame.empty:
        raise ValueError("No valid rows available after cleaning input frame")

    return frame


def _chronological_holdout_split(frame: pd.DataFrame, holdout_days: int) -> tuple[pd.DataFrame, pd.DataFrame]:
    ts = pd.to_datetime(frame["timestamp"], unit="ms", utc=True)
    holdout_cut = ts.max() - pd.Timedelta(days=holdout_days)

    trainval = frame[ts <= holdout_cut].reset_index(drop=True)
    holdout = frame[ts > holdout_cut].reset_index(drop=True)

    if holdout.empty:
        raise ValueError("Holdout split is empty. Try a smaller --holdout-days value.")

    return trainval, holdout


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate trained classifier and print confusion matrix + accuracy.")
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT, help="Path to dense processed CSV")
    parser.add_argument("--models-dir", type=Path, default=DEFAULT_MODELS_DIR, help="Directory containing model_* folders")
    parser.add_argument("--model-dir", type=Path, default=None, help="Specific model directory (overrides --models-dir)")
    parser.add_argument("--holdout-days", type=int, default=60, help="Chronological holdout window size in days")
    parser.add_argument(
        "--label-mode",
        choices=["fixed", "atr_scaled", "cost_aware", "outcome_target_stop"],
        default=None,
        help="Override label mode",
    )
    parser.add_argument("--k", type=float, default=None, help="Override k for ATR-scaled labels")
    parser.add_argument("--fixed-threshold", type=float, default=None, help="Override fixed threshold")
    parser.add_argument(
        "--label-round-trip-cost",
        type=float,
        default=None,
        help="Override round-trip cost for cost_aware labels",
    )
    parser.add_argument(
        "--label-min-edge",
        type=float,
        default=None,
        help="Override edge buffer for cost_aware labels",
    )
    parser.add_argument(
        "--respect-existing-labels",
        action="store_true",
        help="Use label column from input CSV as-is (do not relabel from future_return)",
    )
    parser.add_argument("--output", type=Path, default=None, help="Optional JSON output path")
    args = parser.parse_args()

    frame = _load_input_frame(args.input)

    chosen_model_dir = args.model_dir if args.model_dir else _find_latest_model_dir(args.models_dir)
    metadata = _load_metadata(chosen_model_dir)

    label_mode = args.label_mode or metadata.get("label_mode", "fixed")
    k = args.k if args.k is not None else float(metadata.get("k", DEFAULT_K))
    fixed_threshold = (
        args.fixed_threshold
        if args.fixed_threshold is not None
        else float(metadata.get("fixed_threshold", THRESHOLD))
    )
    label_round_trip_cost = (
        args.label_round_trip_cost
        if args.label_round_trip_cost is not None
        else float(metadata.get("label_round_trip_cost", DEFAULT_LABEL_ROUND_TRIP_COST))
    )
    label_min_edge = (
        args.label_min_edge
        if args.label_min_edge is not None
        else float(metadata.get("label_min_edge", DEFAULT_LABEL_MIN_EDGE))
    )

    respect_existing_labels = bool(
        args.respect_existing_labels
        or bool(metadata.get("respect_existing_labels", False))
    )

    if ("future_return" in frame.columns) and (not respect_existing_labels):
        frame = build_labels_from_future_return(
            frame,
            label_mode=label_mode,
            fixed_threshold=fixed_threshold,
            k=k,
            label_round_trip_cost=label_round_trip_cost,
            label_min_edge=label_min_edge,
        )

    trainval, holdout = _chronological_holdout_split(frame, args.holdout_days)

    classifier_path = chosen_model_dir / "classifier.joblib"
    if not classifier_path.exists():
        raise FileNotFoundError(f"Classifier artifact not found: {classifier_path}")

    clf = joblib.load(classifier_path)

    active_features = metadata.get("active_features") if isinstance(metadata, dict) else None
    feature_columns = FEATURE_COLUMNS
    if isinstance(active_features, list) and active_features:
        missing_features = [feature for feature in active_features if feature not in holdout.columns]
        if missing_features:
            raise ValueError(f"Holdout frame missing active features from metadata: {missing_features}")
        feature_columns = active_features

    X_holdout = holdout[feature_columns].astype(float)
    y_true = holdout["label"].map(LABEL_TO_INT).astype(int)
    y_pred = clf.predict(X_holdout)

    if hasattr(y_pred, "tolist"):
        y_pred = pd.Series(y_pred).astype(int)
    else:
        y_pred = pd.Series(list(y_pred)).astype(int)

    acc = float(accuracy_score(y_true, y_pred))
    f1_macro = float(f1_score(y_true, y_pred, average="macro"))
    cm = confusion_matrix(y_true, y_pred, labels=[0, 1, 2]).tolist()

    report = {
        "model_dir": str(chosen_model_dir),
        "input": str(args.input),
        "holdout_days": args.holdout_days,
        "label_mode": label_mode,
        "k": k,
        "fixed_threshold": fixed_threshold,
        "label_round_trip_cost": label_round_trip_cost,
        "label_min_edge": label_min_edge,
        "respect_existing_labels": respect_existing_labels,
        "trainval_rows": int(len(trainval)),
        "holdout_rows": int(len(holdout)),
        "labels": [INT_TO_LABEL[i] for i in [0, 1, 2]],
        "feature_columns": feature_columns,
        "accuracy": acc,
        "f1_macro": f1_macro,
        "confusion_matrix": cm,
    }

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2), encoding="utf8")
        print(f"Saved evaluation report to {args.output}")

    print("Model:", report["model_dir"])
    print("Holdout rows:", report["holdout_rows"])
    print("Label mode:", report["label_mode"])
    print("k:", f"{report['k']:.4f}")
    print("Fixed threshold:", f"{report['fixed_threshold']:.6f}")
    print("Label round-trip cost:", f"{report['label_round_trip_cost']:.6f}")
    print("Label min edge:", f"{report['label_min_edge']:.6f}")
    print("Respect existing labels:", report["respect_existing_labels"])
    print("Accuracy:", f"{report['accuracy']:.6f}")
    print("F1 macro:", f"{report['f1_macro']:.6f}")
    print("Labels order:", ", ".join(report["labels"]))
    print("Confusion matrix:")
    for row in report["confusion_matrix"]:
        print(row)


if __name__ == "__main__":
    main()
