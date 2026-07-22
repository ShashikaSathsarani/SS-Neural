"""Compare train vs holdout feature drift statistics."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from feature_calculate import FEATURE_COLUMNS


DEFAULT_INPUT = Path(__file__).resolve().parents[1] / "data" / "processed" / "btcusdt_1h_features_cleaned_labeled_dense.csv"


def _safe_std(s: pd.Series) -> float:
    v = float(s.std(ddof=0))
    return v if v > 1e-12 else 1e-12


def main() -> None:
    parser = argparse.ArgumentParser(description="Train-vs-holdout feature drift report.")
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--holdout-days", type=int, default=60)
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()

    frame = pd.read_csv(args.input)
    required = ["timestamp", *FEATURE_COLUMNS]
    missing = [c for c in required if c not in frame.columns]
    if missing:
        raise ValueError(f"Missing required columns: {missing}")

    data = frame.copy()
    data["timestamp"] = pd.to_numeric(data["timestamp"], errors="coerce")
    for col in FEATURE_COLUMNS:
        data[col] = pd.to_numeric(data[col], errors="coerce")
    data = data.dropna(subset=required).sort_values("timestamp").reset_index(drop=True)

    ts = pd.to_datetime(data["timestamp"], unit="ms", utc=True)
    cut = ts.max() - pd.Timedelta(days=int(args.holdout_days))
    train = data[ts <= cut].reset_index(drop=True)
    holdout = data[ts > cut].reset_index(drop=True)

    if train.empty or holdout.empty:
        raise ValueError("Train or holdout split is empty")

    rows = []
    for col in FEATURE_COLUMNS:
        tr = train[col]
        ho = holdout[col]

        tr_mean = float(tr.mean())
        ho_mean = float(ho.mean())
        tr_std = _safe_std(tr)
        ho_std = _safe_std(ho)
        pooled_std = max((tr_std + ho_std) / 2.0, 1e-12)

        mean_shift_sigma = float((ho_mean - tr_mean) / pooled_std)
        std_ratio = float(ho_std / tr_std) if tr_std > 0 else None

        tr_q = tr.quantile([0.1, 0.5, 0.9])
        ho_q = ho.quantile([0.1, 0.5, 0.9])

        rows.append(
            {
                "feature": col,
                "train_mean": tr_mean,
                "holdout_mean": ho_mean,
                "mean_shift_sigma": mean_shift_sigma,
                "train_std": tr_std,
                "holdout_std": ho_std,
                "std_ratio": std_ratio,
                "train_q10": float(tr_q.loc[0.1]),
                "train_q50": float(tr_q.loc[0.5]),
                "train_q90": float(tr_q.loc[0.9]),
                "holdout_q10": float(ho_q.loc[0.1]),
                "holdout_q50": float(ho_q.loc[0.5]),
                "holdout_q90": float(ho_q.loc[0.9]),
            }
        )

    drift = pd.DataFrame(rows)
    drift["abs_mean_shift_sigma"] = drift["mean_shift_sigma"].abs()

    severe = drift[drift["abs_mean_shift_sigma"] >= 1.0].sort_values("abs_mean_shift_sigma", ascending=False)
    moderate = drift[(drift["abs_mean_shift_sigma"] >= 0.5) & (drift["abs_mean_shift_sigma"] < 1.0)].sort_values(
        "abs_mean_shift_sigma", ascending=False
    )

    summary = {
        "input": str(args.input),
        "holdout_days": int(args.holdout_days),
        "train_rows": int(len(train)),
        "holdout_rows": int(len(holdout)),
        "severe_shift_features_count_abs_mean_shift_ge_1": int(len(severe)),
        "moderate_shift_features_count_abs_mean_shift_ge_0_5": int(len(moderate)),
        "top_abs_mean_shifts": drift.sort_values("abs_mean_shift_sigma", ascending=False)
        .head(8)[["feature", "mean_shift_sigma", "std_ratio"]]
        .to_dict(orient="records"),
        "feature_rows": drift.to_dict(orient="records"),
    }

    print("Drift summary")
    print(f"train_rows={summary['train_rows']} holdout_rows={summary['holdout_rows']}")
    print(f"severe_shift_features={summary['severe_shift_features_count_abs_mean_shift_ge_1']}")
    print(f"moderate_shift_features={summary['moderate_shift_features_count_abs_mean_shift_ge_0_5']}")
    print("Top abs mean shifts:")
    for row in summary["top_abs_mean_shifts"]:
        print(
            f"{row['feature']}: mean_shift_sigma={row['mean_shift_sigma']:.3f} std_ratio={row['std_ratio']:.3f}"
        )

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(summary, indent=2), encoding="utf8")
        print(f"Saved drift report to {args.output}")


if __name__ == "__main__":
    main()
