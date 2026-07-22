"""Row-by-row validation for processed feature/label CSV integrity.

This script independently recalculates core features + labels from raw OHLCV
and compares them against a processed CSV to detect calculation/alignment issues.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd


DEFAULT_RAW = Path(__file__).resolve().parents[1] / "data" / "raw" / "btcusdt_1h_cleaned.csv"
DEFAULT_PROCESSED = Path(__file__).resolve().parents[1] / "data" / "processed" / "btcusdt_1h_features_cleaned_labeled_dense.csv"

FEATURES_TO_CHECK = [
    "return_5_normalized",
    "return_30_normalized",
    "atr_normalized",
    "volume_ratio",
    "candle_body_ratio",
    "hour_sin",
    "hour_cos",
    "future_return",
]


def _load_raw(path: Path) -> pd.DataFrame:
    if not path.exists():
        raise FileNotFoundError(f"Raw file not found: {path}")

    raw = pd.read_csv(path)
    required = ["timestamp", "open", "high", "low", "close", "volume", "taker_buy_volume"]
    missing = [c for c in required if c not in raw.columns]
    if missing:
        raise ValueError(f"Raw CSV missing required columns: {missing}")

    frame = raw.copy()
    for col in required:
        frame[col] = pd.to_numeric(frame[col], errors="coerce")

    frame = frame.dropna(subset=required)
    frame = frame.drop_duplicates(subset=["timestamp"], keep="last")
    frame = frame.sort_values("timestamp").reset_index(drop=True)

    if frame.empty:
        raise ValueError("Raw frame is empty after cleaning")

    return frame


def _independent_features(frame: pd.DataFrame, horizon_bars: int) -> pd.DataFrame:
    f = frame.copy()

    f["return_5_normalized"] = f["close"].pct_change(5)
    f["return_30_normalized"] = f["close"].pct_change(30)

    prev_close = f["close"].shift(1)
    tr = pd.concat(
        [
            f["high"] - f["low"],
            (f["high"] - prev_close).abs(),
            (f["low"] - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    atr14 = tr.rolling(14).mean()
    f["atr_normalized"] = atr14 / f["close"].replace(0, np.nan)

    vol_ma_20 = f["volume"].rolling(20).mean()
    f["volume_ratio"] = f["volume"] / vol_ma_20.replace(0, np.nan)

    hl = (f["high"] - f["low"]).replace(0, np.nan)
    f["candle_body_ratio"] = (f["close"] - f["open"]).abs() / hl

    ts = pd.to_datetime(f["timestamp"], unit="ms", utc=True)
    hour_angle = 2 * np.pi * ts.dt.hour / 24.0
    f["hour_sin"] = np.sin(hour_angle)
    f["hour_cos"] = np.cos(hour_angle)

    if int(horizon_bars) < 1:
        raise ValueError("horizon_bars must be >= 1")
    f["future_return"] = f["close"].shift(-int(horizon_bars)) / f["close"] - 1
    return f


def _build_labels(
    frame: pd.DataFrame,
    label_mode: str,
    fixed_threshold: float,
    k: float,
    label_round_trip_cost: float,
    label_min_edge: float,
) -> pd.Series:
    if label_mode == "fixed":
        threshold = pd.Series(float(fixed_threshold), index=frame.index, dtype=float)
    elif label_mode == "atr_scaled":
        threshold = float(k) * frame["atr_normalized"].abs()
    elif label_mode == "cost_aware":
        atr_component = float(k) * frame["atr_normalized"].abs()
        base_component = pd.Series(float(fixed_threshold), index=frame.index, dtype=float)
        cost_component = pd.Series(
            max(0.0, float(label_round_trip_cost) + float(label_min_edge)),
            index=frame.index,
            dtype=float,
        )
        threshold = pd.concat([atr_component, base_component, cost_component], axis=1).max(axis=1)
    else:
        raise ValueError(f"Unsupported label mode: {label_mode}")

    labels = np.select(
        [frame["future_return"] > threshold, frame["future_return"] < -threshold],
        ["UP", "DOWN"],
        default="STEADY",
    )
    return pd.Series(labels, index=frame.index, dtype="string")


def _load_processed(path: Path) -> pd.DataFrame:
    if not path.exists():
        raise FileNotFoundError(f"Processed file not found: {path}")

    frame = pd.read_csv(path)
    required = ["timestamp", *FEATURES_TO_CHECK, "label"]
    missing = [c for c in required if c not in frame.columns]
    if missing:
        raise ValueError(f"Processed CSV missing required columns: {missing}")

    out = frame.copy()
    out["timestamp"] = pd.to_numeric(out["timestamp"], errors="coerce")
    for c in FEATURES_TO_CHECK:
        out[c] = pd.to_numeric(out[c], errors="coerce")
    out["label"] = out["label"].astype("string")

    out = out.dropna(subset=["timestamp"]).sort_values("timestamp").reset_index(drop=True)
    out = out.drop_duplicates(subset=["timestamp"], keep="last").reset_index(drop=True)
    return out


def _compare_numeric(merged: pd.DataFrame, col: str, tol: float) -> dict:
    proc_col = f"{col}_proc"
    ind_col = f"{col}_ind"
    diff = (merged[proc_col] - merged[ind_col]).abs()
    valid = diff.dropna()
    mismatches = int((valid > tol).sum())

    return {
        "max_abs_diff": float(valid.max()) if not valid.empty else None,
        "mean_abs_diff": float(valid.mean()) if not valid.empty else None,
        "mismatch_count": mismatches,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate processed features/labels against independent recomputation.")
    parser.add_argument("--raw", type=Path, default=DEFAULT_RAW)
    parser.add_argument("--processed", type=Path, default=DEFAULT_PROCESSED)
    parser.add_argument("--label-mode", choices=["fixed", "atr_scaled", "cost_aware"], default="atr_scaled")
    parser.add_argument("--k", type=float, default=0.24)
    parser.add_argument("--fixed-threshold", type=float, default=0.003)
    parser.add_argument("--label-round-trip-cost", type=float, default=0.0012)
    parser.add_argument("--label-min-edge", type=float, default=0.0003)
    parser.add_argument("--horizon-bars", type=int, default=1)
    parser.add_argument("--tolerance", type=float, default=1e-9)
    parser.add_argument("--sample-size", type=int, default=10)
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()

    raw = _load_raw(args.raw)
    ind = _independent_features(raw, horizon_bars=args.horizon_bars)
    ind["label_ind"] = _build_labels(
        ind,
        label_mode=args.label_mode,
        fixed_threshold=args.fixed_threshold,
        k=args.k,
        label_round_trip_cost=args.label_round_trip_cost,
        label_min_edge=args.label_min_edge,
    )

    proc = _load_processed(args.processed)

    compare_cols = ["timestamp", *FEATURES_TO_CHECK]
    merged = proc[["timestamp", *FEATURES_TO_CHECK, "label"]].merge(
        ind[["timestamp", *FEATURES_TO_CHECK, "label_ind"]],
        on="timestamp",
        how="inner",
        suffixes=("_proc", "_ind"),
    )

    numeric_results = {
        col: _compare_numeric(merged, col, args.tolerance) for col in FEATURES_TO_CHECK
    }

    label_mismatch_mask = merged["label"] != merged["label_ind"]
    label_mismatch_count = int(label_mismatch_mask.sum())

    sample_rows = merged[label_mismatch_mask][["timestamp", "label", "label_ind"]].head(args.sample_size)

    report = {
        "raw_rows": int(len(raw)),
        "processed_rows": int(len(proc)),
        "merged_rows": int(len(merged)),
        "label_mode": args.label_mode,
        "k": float(args.k),
        "fixed_threshold": float(args.fixed_threshold),
        "horizon_bars": int(args.horizon_bars),
        "tolerance": float(args.tolerance),
        "label_mismatch_count": label_mismatch_count,
        "numeric_diffs": numeric_results,
        "label_mismatch_examples": sample_rows.to_dict(orient="records"),
    }

    print("Validation summary")
    print(f"raw_rows={report['raw_rows']}")
    print(f"processed_rows={report['processed_rows']}")
    print(f"merged_rows={report['merged_rows']}")
    print(f"label_mismatch_count={report['label_mismatch_count']}")
    for col in FEATURES_TO_CHECK:
        stats = numeric_results[col]
        print(
            f"{col}: mismatch_count={stats['mismatch_count']} "
            f"max_abs_diff={stats['max_abs_diff']} "
            f"mean_abs_diff={stats['mean_abs_diff']}"
        )

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2), encoding="utf8")
        print(f"Saved report to {args.output}")


if __name__ == "__main__":
    main()
