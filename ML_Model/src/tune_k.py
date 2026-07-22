"""Tune ATR-scaled label multiplier k using chronological validation.

Workflow:
- Split data chronologically into train / tuning / final holdout.
- For each k, re-label with threshold = k * atr_normalized.
- Train on train block, score on tuning block.
- Run walk-forward robustness on train+tuning.
- Rank k values with a composite score and save results.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score, recall_score

from feature_calculate import FEATURE_COLUMNS, THRESHOLD, build_labels_from_future_return

LABEL_TO_INT = {"DOWN": 0, "STEADY": 1, "UP": 2}

DEFAULT_INPUT = Path(__file__).resolve().parents[1] / "data" / "processed" / "btcusdt_1h_features_cleaned_labeled_dense.csv"
DEFAULT_OUTPUT_DIR = Path(__file__).resolve().parents[1] / "models"


def _build_classifier():
    try:
        from xgboost import XGBClassifier

        return XGBClassifier(n_estimators=200, use_label_encoder=False, eval_metric="mlogloss")
    except Exception:
        from sklearn.ensemble import HistGradientBoostingClassifier

        return HistGradientBoostingClassifier(max_iter=200)


def _load_base_frame(path: Path) -> pd.DataFrame:
    if not path.exists():
        raise FileNotFoundError(f"Input CSV not found: {path}")

    frame = pd.read_csv(path)
    required = ["timestamp", *FEATURE_COLUMNS, "future_return", "atr_normalized"]
    missing = [c for c in required if c not in frame.columns]
    if missing:
        raise ValueError(f"Input CSV missing required columns: {missing}")

    frame = frame.copy()
    frame["timestamp"] = pd.to_numeric(frame["timestamp"], errors="coerce")
    for col in FEATURE_COLUMNS + ["future_return", "atr_normalized"]:
        frame[col] = pd.to_numeric(frame[col], errors="coerce")

    frame = frame.dropna(subset=required).sort_values("timestamp").reset_index(drop=True)
    if frame.empty:
        raise ValueError("Input frame is empty after cleaning")
    return frame


def _chrono_three_way_split(frame: pd.DataFrame, train_ratio: float = 0.70, tune_ratio: float = 0.15):
    n = len(frame)
    train_end = int(n * train_ratio)
    tune_end = int(n * (train_ratio + tune_ratio))

    train = frame.iloc[:train_end].reset_index(drop=True)
    tune = frame.iloc[train_end:tune_end].reset_index(drop=True)
    holdout = frame.iloc[tune_end:].reset_index(drop=True)
    if train.empty or tune.empty or holdout.empty:
        raise ValueError("Three-way split produced an empty block; adjust split ratios")
    return train, tune, holdout


def _evaluate_train_tune(train: pd.DataFrame, tune: pd.DataFrame) -> dict:
    model = _build_classifier()

    X_train = train[FEATURE_COLUMNS].astype(float)
    y_train = train["label"].map(LABEL_TO_INT).astype(int)
    X_tune = tune[FEATURE_COLUMNS].astype(float)
    y_tune = tune["label"].map(LABEL_TO_INT).astype(int)

    model.fit(X_train, y_train)
    pred = pd.Series(model.predict(X_tune)).astype(int)

    return {
        "accuracy": float(accuracy_score(y_tune, pred)),
        "f1_macro": float(f1_score(y_tune, pred, average="macro")),
        "recall_up": float(recall_score(y_tune, pred, labels=[2], average="macro", zero_division=0)),
        "recall_down": float(recall_score(y_tune, pred, labels=[0], average="macro", zero_division=0)),
        "confusion_matrix": confusion_matrix(y_tune, pred, labels=[0, 1, 2]).tolist(),
    }


def _walk_forward_robustness(frame: pd.DataFrame, initial_train_days: int = 365, val_days: int = 30) -> dict:
    ts = pd.to_datetime(frame["timestamp"], unit="ms", utc=True)
    df = frame.copy()
    df["ts"] = ts

    train_start = df["ts"].min()
    train_end = train_start + pd.Timedelta(days=initial_train_days)
    f1_scores = []

    while train_end + pd.Timedelta(days=val_days) <= df["ts"].max():
        train_window = df[(df["ts"] >= train_start) & (df["ts"] <= train_end)]
        val_end = train_end + pd.Timedelta(days=val_days)
        val_window = df[(df["ts"] > train_end) & (df["ts"] <= val_end)]

        if len(train_window) < 100 or len(val_window) < 20:
            break

        model = _build_classifier()
        X_train = train_window[FEATURE_COLUMNS].astype(float)
        y_train = train_window["label"].map(LABEL_TO_INT).astype(int)
        X_val = val_window[FEATURE_COLUMNS].astype(float)
        y_val = val_window["label"].map(LABEL_TO_INT).astype(int)

        model.fit(X_train, y_train)
        pred = pd.Series(model.predict(X_val)).astype(int)
        f1_scores.append(float(f1_score(y_val, pred, average="macro")))

        train_end = val_end

    if not f1_scores:
        return {"wf_fold_count": 0, "wf_f1_mean": 0.0, "wf_f1_std": 1.0}

    return {
        "wf_fold_count": len(f1_scores),
        "wf_f1_mean": float(np.mean(f1_scores)),
        "wf_f1_std": float(np.std(f1_scores)),
    }


def _steady_penalty(pct_steady: float, lower: float = 0.40, upper: float = 0.60) -> float:
    if lower <= pct_steady <= upper:
        return 0.0
    if pct_steady < lower:
        return lower - pct_steady
    return pct_steady - upper


def main() -> None:
    parser = argparse.ArgumentParser(description="Tune ATR multiplier k for label generation.")
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--k-values", type=str, default="0.2,0.3,0.4,0.5,0.6,0.7,0.8,1.0")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--fixed-threshold", type=float, default=THRESHOLD)
    args = parser.parse_args()

    base = _load_base_frame(args.input)
    k_values = [float(x.strip()) for x in args.k_values.split(",") if x.strip()]
    if not k_values:
        raise ValueError("No valid k values provided")

    rows = []
    for k in k_values:
        labeled = build_labels_from_future_return(
            base,
            label_mode="atr_scaled",
            fixed_threshold=args.fixed_threshold,
            k=k,
        )
        labeled = labeled.dropna(subset=["label"]).reset_index(drop=True)

        train, tune, holdout = _chrono_three_way_split(labeled)
        quick = _evaluate_train_tune(train, tune)
        wf = _walk_forward_robustness(pd.concat([train, tune], ignore_index=True))

        pct_steady = float((train["label"] == "STEADY").mean())
        minority_recall = float((quick["recall_up"] + quick["recall_down"]) / 2.0)
        penalty = _steady_penalty(pct_steady)
        score = float(
            wf["wf_f1_mean"]
            + 0.25 * minority_recall
            - penalty
            - 0.1 * wf["wf_f1_std"]
        )

        rows.append(
            {
                "k": k,
                "score": score,
                "train_rows": len(train),
                "tune_rows": len(tune),
                "holdout_rows": len(holdout),
                "train_pct_steady": pct_steady,
                "tune_accuracy": quick["accuracy"],
                "tune_f1_macro": quick["f1_macro"],
                "tune_recall_up": quick["recall_up"],
                "tune_recall_down": quick["recall_down"],
                "wf_fold_count": wf["wf_fold_count"],
                "wf_f1_mean": wf["wf_f1_mean"],
                "wf_f1_std": wf["wf_f1_std"],
                "tune_confusion_matrix": json.dumps(quick["confusion_matrix"]),
            }
        )
        print(
            f"k={k:.3f} score={score:.4f} tune_f1={quick['f1_macro']:.4f} "
            f"steady={pct_steady:.4f} wf_mean={wf['wf_f1_mean']:.4f}"
        )

    results = pd.DataFrame(rows).sort_values("score", ascending=False).reset_index(drop=True)
    best = results.iloc[0].to_dict()

    args.output_dir.mkdir(parents=True, exist_ok=True)
    csv_path = args.output_dir / "k_search_results.csv"
    json_path = args.output_dir / "k_search_summary.json"

    results.to_csv(csv_path, index=False)
    summary = {
        "input": str(args.input),
        "k_values": k_values,
        "best_k": float(best["k"]),
        "best_score": float(best["score"]),
        "best_row": {
            k: (float(v) if isinstance(v, (np.floating, float, int)) else v)
            for k, v in best.items()
        },
    }
    json_path.write_text(json.dumps(summary, indent=2), encoding="utf8")

    print(f"Saved k-search table to {csv_path}")
    print(f"Saved k-search summary to {json_path}")
    print(f"Best k: {summary['best_k']:.4f}")


if __name__ == "__main__":
    main()
