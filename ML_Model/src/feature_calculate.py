"""Calculate the final training dataset from cleaned Binance candle data.

This script expects the output from `src.data_clean`, computes the 15
feature columns, creates the future return and class label, and writes a
walk-forward-ready dataset containing timestamp, features, future_return,
and label.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd


DEFAULT_INPUT = Path("data/cleaned/btcusdt_1h_cleaned.csv")
DEFAULT_OUTPUT = Path("data/processed/btcusdt_1h_features_cleaned_labeled.csv")

THRESHOLD = 0.003
DEFAULT_K = 0.5
DEFAULT_LABEL_ROUND_TRIP_COST = 0.0012
DEFAULT_LABEL_MIN_EDGE = 0.0003
DEFAULT_HORIZON_BARS = 1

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


def load_clean_data(path: Path) -> pd.DataFrame:
    if not path.exists():
        raise FileNotFoundError(f"Cleaned data file not found: {path}")
    frame = pd.read_csv(path)
    required_columns = ["timestamp", "open", "high", "low", "close", "volume", "taker_buy_volume"]
    missing = [column for column in required_columns if column not in frame.columns]
    if missing:
        raise ValueError(f"Cleaned data is missing required columns: {missing}")
    return frame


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


def add_features(frame: pd.DataFrame) -> pd.DataFrame:
    frame = frame.copy().sort_values("timestamp").reset_index(drop=True)

    close = frame["close"]
    high = frame["high"]
    low = frame["low"]
    open_ = frame["open"]
    volume = frame["volume"]

    frame["return_5_normalized"] = close.pct_change(5)
    frame["return_30_normalized"] = close.pct_change(30)
    frame["rsi_14"] = _rsi(close, 14)
    frame["adx"] = _adx(frame, 14)

    atr = _atr(frame, 14)
    frame["atr_normalized"] = atr / close

    rolling_mean_20 = close.rolling(20).mean()
    rolling_std_20 = close.rolling(20).std(ddof=0)
    upper_band = rolling_mean_20 + (2 * rolling_std_20)
    lower_band = rolling_mean_20 - (2 * rolling_std_20)
    band_width = (upper_band - lower_band).replace(0, np.nan)
    frame["bb_position"] = (close - lower_band) / band_width

    ema200 = close.ewm(span=200, adjust=False).mean()
    frame["dist_from_ema200"] = (close - ema200) / ema200.replace(0, np.nan)
    frame["dist_from_high_20"] = (close - high.rolling(20).max()) / close
    frame["dist_from_low_20"] = (close - low.rolling(20).min()) / close

    volume_ma_20 = volume.rolling(20).mean()
    frame["volume_ratio"] = volume / volume_ma_20

    rolling_vwap = (close * volume).rolling(20).sum() / volume.rolling(20).sum().replace(0, np.nan)
    frame["price_vs_vwap"] = (close - rolling_vwap) / rolling_vwap

    frame["candle_body_ratio"] = (close - open_).abs() / (high - low).replace(0, np.nan)

    taker_buy_volume = frame["taker_buy_volume"].fillna(0)
    cvd = taker_buy_volume - (volume - taker_buy_volume)
    frame["cvd_normalized"] = cvd.rolling(20).mean() / volume_ma_20

    timestamp = pd.to_datetime(frame["timestamp"], unit="ms", utc=True)
    hour_angle = 2 * np.pi * timestamp.dt.hour / 24.0
    frame["hour_sin"] = np.sin(hour_angle)
    frame["hour_cos"] = np.cos(hour_angle)

    return frame


def build_labels_from_future_return(
    frame: pd.DataFrame,
    label_mode: str = "fixed",
    fixed_threshold: float = THRESHOLD,
    k: float = DEFAULT_K,
    label_round_trip_cost: float = DEFAULT_LABEL_ROUND_TRIP_COST,
    label_min_edge: float = DEFAULT_LABEL_MIN_EDGE,
) -> pd.DataFrame:
    frame = frame.copy()
    if "future_return" not in frame.columns:
        raise ValueError("future_return column is required to build labels")

    if label_mode == "fixed":
        threshold = pd.Series(fixed_threshold, index=frame.index, dtype=float)
    elif label_mode == "atr_scaled":
        if "atr_normalized" not in frame.columns:
            raise ValueError("atr_normalized column is required for atr_scaled labels")
        threshold = k * pd.to_numeric(frame["atr_normalized"], errors="coerce").abs()
    elif label_mode == "cost_aware":
        if "atr_normalized" not in frame.columns:
            raise ValueError("atr_normalized column is required for cost_aware labels")
        atr_component = k * pd.to_numeric(frame["atr_normalized"], errors="coerce").abs()
        base_component = pd.Series(fixed_threshold, index=frame.index, dtype=float)
        cost_component = pd.Series(
            max(0.0, float(label_round_trip_cost) + float(label_min_edge)),
            index=frame.index,
            dtype=float,
        )
        threshold = pd.concat([atr_component, base_component, cost_component], axis=1).max(axis=1)
    else:
        raise ValueError(f"Unsupported label_mode: {label_mode}")

    frame["label"] = np.select(
        [frame["future_return"] > threshold, frame["future_return"] < -threshold],
        ["UP", "DOWN"],
        default="STEADY",
    )
    frame["label"] = frame["label"].astype("string")
    return frame


def add_label(
    frame: pd.DataFrame,
    label_mode: str = "fixed",
    fixed_threshold: float = THRESHOLD,
    k: float = DEFAULT_K,
    label_round_trip_cost: float = DEFAULT_LABEL_ROUND_TRIP_COST,
    label_min_edge: float = DEFAULT_LABEL_MIN_EDGE,
    horizon_bars: int = DEFAULT_HORIZON_BARS,
) -> pd.DataFrame:
    frame = frame.copy().sort_values("timestamp").reset_index(drop=True)
    if int(horizon_bars) < 1:
        raise ValueError("horizon_bars must be >= 1")
    frame["future_return"] = frame["close"].shift(-int(horizon_bars)) / frame["close"] - 1
    frame = build_labels_from_future_return(
        frame,
        label_mode=label_mode,
        fixed_threshold=fixed_threshold,
        k=k,
        label_round_trip_cost=label_round_trip_cost,
        label_min_edge=label_min_edge,
    )
    frame = frame.dropna(subset=["future_return", "label"]).reset_index(drop=True)
    return frame


def keep_training_columns(frame: pd.DataFrame) -> pd.DataFrame:
    required_columns = ["timestamp", *FEATURE_COLUMNS, "future_return", "label"]
    missing = [column for column in required_columns if column not in frame.columns]
    if missing:
        raise ValueError(f"Feature data is missing required columns: {missing}")
    return frame[required_columns].copy()


def save_feature_data(frame: pd.DataFrame, output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(output_path, index=False)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Calculate timestamp, 15 features, future_return, and label for model training."
    )
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT, help="Path to the cleaned CSV file")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="Path for the feature CSV file")
    parser.add_argument(
        "--label-mode",
        choices=["fixed", "atr_scaled", "cost_aware"],
        default="fixed",
        help="Labeling mode: fixed threshold, ATR-scaled threshold, or cost-aware threshold",
    )
    parser.add_argument("--k", type=float, default=DEFAULT_K, help="Multiplier for ATR-scaled threshold")
    parser.add_argument("--fixed-threshold", type=float, default=THRESHOLD, help="Fixed return threshold")
    parser.add_argument(
        "--horizon-bars",
        type=int,
        default=DEFAULT_HORIZON_BARS,
        help="Forward return horizon in bars (e.g. 1 for next bar, 3 for 3 bars)",
    )
    parser.add_argument(
        "--label-round-trip-cost",
        type=float,
        default=DEFAULT_LABEL_ROUND_TRIP_COST,
        help="Estimated round-trip trading cost used in cost_aware labels",
    )
    parser.add_argument(
        "--label-min-edge",
        type=float,
        default=DEFAULT_LABEL_MIN_EDGE,
        help="Extra edge buffer added on top of cost for cost_aware labels",
    )
    args = parser.parse_args()

    clean_frame = load_clean_data(args.input)
    feature_frame = add_features(clean_frame)
    labeled_frame = add_label(
        feature_frame,
        label_mode=args.label_mode,
        fixed_threshold=args.fixed_threshold,
        k=args.k,
        label_round_trip_cost=args.label_round_trip_cost,
        label_min_edge=args.label_min_edge,
        horizon_bars=args.horizon_bars,
    )
    training_frame = keep_training_columns(labeled_frame)
    save_feature_data(training_frame, args.output)

    print(f"Saved {len(training_frame):,} training rows to {args.output}")
    print(f"Columns kept: {', '.join(['timestamp', *FEATURE_COLUMNS, 'future_return', 'label'])}")


if __name__ == "__main__":
    main()