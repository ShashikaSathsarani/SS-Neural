"""Audit 200 random processed rows against independent feature/label recomputation."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd


DEFAULT_RAW = Path(__file__).resolve().parents[1] / "data" / "raw" / "btcusdt_1h_cleaned.csv"
DEFAULT_PROCESSED = Path(__file__).resolve().parents[1] / "data" / "processed" / "btcusdt_1h_features_cleaned_labeled_dense.csv"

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


def _rsi(close: pd.Series, period: int = 14) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / period, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / period, adjust=False).mean()
    rs = gain / loss.replace(0, np.nan)
    return 100 - (100 / (1 + rs))


def _atr(frame: pd.DataFrame, period: int = 14) -> pd.Series:
    previous_close = frame["close"].shift(1)
    true_range = pd.concat(
        [
            frame["high"] - frame["low"],
            (frame["high"] - previous_close).abs(),
            (frame["low"] - previous_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    return true_range.rolling(period).mean()


def _adx(frame: pd.DataFrame, period: int = 14) -> pd.Series:
    up_move = frame["high"].diff()
    down_move = -frame["low"].diff()

    plus_dm = np.where((up_move > down_move) & (up_move > 0), up_move, 0.0)
    minus_dm = np.where((down_move > up_move) & (down_move > 0), down_move, 0.0)

    atr = _atr(frame, period)
    plus_di = 100 * pd.Series(plus_dm, index=frame.index).rolling(period).mean() / atr.replace(0, np.nan)
    minus_di = 100 * pd.Series(minus_dm, index=frame.index).rolling(period).mean() / atr.replace(0, np.nan)

    dx = 100 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0, np.nan)
    return dx.rolling(period).mean()


def _independent_feature_frame(raw: pd.DataFrame, horizon_bars: int) -> pd.DataFrame:
    f = raw.copy().sort_values("timestamp").reset_index(drop=True)
    close = f["close"]
    high = f["high"]
    low = f["low"]
    open_ = f["open"]
    volume = f["volume"]

    f["return_5_normalized"] = close.pct_change(5)
    f["return_30_normalized"] = close.pct_change(30)
    f["rsi_14"] = _rsi(close, 14)
    f["adx"] = _adx(f, 14)

    atr = _atr(f, 14)
    f["atr_normalized"] = atr / close

    rolling_mean_20 = close.rolling(20).mean()
    rolling_std_20 = close.rolling(20).std(ddof=0)
    upper_band = rolling_mean_20 + (2 * rolling_std_20)
    lower_band = rolling_mean_20 - (2 * rolling_std_20)
    band_width = (upper_band - lower_band).replace(0, np.nan)
    f["bb_position"] = (close - lower_band) / band_width

    ema200 = close.ewm(span=200, adjust=False).mean()
    f["dist_from_ema200"] = (close - ema200) / ema200.replace(0, np.nan)
    f["dist_from_high_20"] = (close - high.rolling(20).max()) / close
    f["dist_from_low_20"] = (close - low.rolling(20).min()) / close

    volume_ma_20 = volume.rolling(20).mean()
    f["volume_ratio"] = volume / volume_ma_20

    rolling_vwap = (close * volume).rolling(20).sum() / volume.rolling(20).sum().replace(0, np.nan)
    f["price_vs_vwap"] = (close - rolling_vwap) / rolling_vwap

    f["candle_body_ratio"] = (close - open_).abs() / (high - low).replace(0, np.nan)

    taker_buy_volume = f["taker_buy_volume"].fillna(0)
    cvd = taker_buy_volume - (volume - taker_buy_volume)
    f["cvd_normalized"] = cvd.rolling(20).mean() / volume_ma_20

    ts = pd.to_datetime(f["timestamp"], unit="ms", utc=True)
    hour_angle = 2 * np.pi * ts.dt.hour / 24.0
    f["hour_sin"] = np.sin(hour_angle)
    f["hour_cos"] = np.cos(hour_angle)

    f["future_return"] = f["close"].shift(-int(horizon_bars)) / f["close"] - 1
    return f


def _build_labels(
    frame: pd.DataFrame,
    label_mode: str,
    k: float,
    fixed_threshold: float,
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


def main() -> None:
    parser = argparse.ArgumentParser(description="Audit random rows against independent feature and label recomputation.")
    parser.add_argument("--raw", type=Path, default=DEFAULT_RAW)
    parser.add_argument("--processed", type=Path, default=DEFAULT_PROCESSED)
    parser.add_argument("--label-mode", choices=["fixed", "atr_scaled", "cost_aware"], default="cost_aware")
    parser.add_argument("--k", type=float, default=0.24)
    parser.add_argument("--fixed-threshold", type=float, default=0.003)
    parser.add_argument("--label-round-trip-cost", type=float, default=0.0012)
    parser.add_argument("--label-min-edge", type=float, default=0.0003)
    parser.add_argument("--horizon-bars", type=int, default=1)
    parser.add_argument("--sample-size", type=int, default=200)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--tolerance", type=float, default=1e-9)
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()

    raw = pd.read_csv(args.raw)
    for col in ["timestamp", "open", "high", "low", "close", "volume", "taker_buy_volume"]:
        raw[col] = pd.to_numeric(raw[col], errors="coerce")
    raw = raw.dropna(subset=["timestamp", "open", "high", "low", "close", "volume", "taker_buy_volume"])
    raw = raw.drop_duplicates(subset=["timestamp"], keep="last").sort_values("timestamp").reset_index(drop=True)

    proc = pd.read_csv(args.processed)
    required_proc = ["timestamp", *FEATURE_COLUMNS, "future_return", "label"]
    missing = [c for c in required_proc if c not in proc.columns]
    if missing:
        raise ValueError(f"Processed CSV missing required columns: {missing}")
    proc = proc.copy()
    proc["timestamp"] = pd.to_numeric(proc["timestamp"], errors="coerce")
    for col in FEATURE_COLUMNS + ["future_return"]:
        proc[col] = pd.to_numeric(proc[col], errors="coerce")
    proc["label"] = proc["label"].astype("string")
    proc = proc.dropna(subset=["timestamp"]).drop_duplicates(subset=["timestamp"], keep="last")

    ind = _independent_feature_frame(raw, horizon_bars=args.horizon_bars)
    ind["label_ind"] = _build_labels(
        ind,
        label_mode=args.label_mode,
        k=args.k,
        fixed_threshold=args.fixed_threshold,
        label_round_trip_cost=args.label_round_trip_cost,
        label_min_edge=args.label_min_edge,
    )

    merged = proc[["timestamp", *FEATURE_COLUMNS, "future_return", "label"]].merge(
        ind[["timestamp", *FEATURE_COLUMNS, "future_return", "label_ind"]],
        on="timestamp",
        how="inner",
        suffixes=("_proc", "_ind"),
    )

    if len(merged) < args.sample_size:
        raise ValueError(f"Not enough rows to sample: have {len(merged)}, need {args.sample_size}")

    sample = merged.sample(n=int(args.sample_size), random_state=int(args.seed)).sort_values("timestamp")

    mismatch_counts: dict[str, int] = {}
    max_abs_diff: dict[str, float] = {}
    for col in FEATURE_COLUMNS + ["future_return"]:
        diff = (sample[f"{col}_proc"] - sample[f"{col}_ind"]).abs()
        mismatch_counts[col] = int((diff > args.tolerance).sum())
        max_abs_diff[col] = float(diff.max())

    label_mismatch_mask = sample["label"] != sample["label_ind"]
    label_mismatch_count = int(label_mismatch_mask.sum())

    report = {
        "sample_size": int(args.sample_size),
        "seed": int(args.seed),
        "label_mode": args.label_mode,
        "horizon_bars": int(args.horizon_bars),
        "k": float(args.k),
        "fixed_threshold": float(args.fixed_threshold),
        "label_round_trip_cost": float(args.label_round_trip_cost),
        "label_min_edge": float(args.label_min_edge),
        "tolerance": float(args.tolerance),
        "feature_mismatch_counts": mismatch_counts,
        "feature_max_abs_diff": max_abs_diff,
        "label_mismatch_count": label_mismatch_count,
        "label_mismatch_examples": sample[label_mismatch_mask][["timestamp", "label", "label_ind"]].head(20).to_dict(orient="records"),
    }

    print("Random-row audit summary")
    print(f"sample_size={report['sample_size']}")
    print(f"label_mismatch_count={report['label_mismatch_count']}")
    total_feature_mismatches = int(sum(mismatch_counts.values()))
    print(f"total_feature_mismatches={total_feature_mismatches}")
    for col in FEATURE_COLUMNS + ["future_return"]:
        print(f"{col}: mismatches={mismatch_counts[col]} max_abs_diff={max_abs_diff[col]}")

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2), encoding="utf8")
        print(f"Saved report to {args.output}")


if __name__ == "__main__":
    main()
