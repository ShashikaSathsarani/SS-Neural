"""Clean raw Binance candles.

This script only cleans the raw CSV produced by `fetch_binance_raw.py`.
It does not create features.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd


DEFAULT_INPUT = Path("data/raw/btcusdt_1h_raw.csv")
DEFAULT_OUTPUT = Path("data/cleaned/btcusdt_1h_cleaned.csv")
ONE_HOUR_MS = 60 * 60 * 1000
MAX_FORWARD_FILL_GAP = 3

NUMERIC_COLUMNS = [
    "timestamp",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "close_time",
    "quote_volume",
    "trades",
    "taker_buy_volume",
    "taker_buy_quote",
]


def load_raw_data(path: Path) -> pd.DataFrame:
    if not path.exists():
        raise FileNotFoundError(f"Raw data file not found: {path}")
    frame = pd.read_csv(path)
    missing = [column for column in NUMERIC_COLUMNS if column not in frame.columns]
    if missing:
        raise ValueError(f"Raw data is missing required columns: {missing}")
    return frame


def clean_raw_data(frame: pd.DataFrame) -> pd.DataFrame:
    frame = frame.copy()
    frame[NUMERIC_COLUMNS] = frame[NUMERIC_COLUMNS].apply(pd.to_numeric, errors="coerce")
    frame = frame.dropna(subset=["timestamp", "open", "high", "low", "close", "volume"])
    frame = frame.drop_duplicates(subset=["timestamp"], keep="last")
    frame = frame.sort_values("timestamp").reset_index(drop=True)

    frame = frame[(frame[["open", "high", "low", "close"]] > 0).all(axis=1)]
    frame = frame[frame["volume"] > 0]
    frame = frame[frame["high"] >= frame[["open", "close", "low"]].max(axis=1)]
    frame = frame[frame["low"] <= frame[["open", "close", "high"]].min(axis=1)]

    if frame.empty:
        return frame.reset_index(drop=True)

    frame = frame.sort_values("timestamp").reset_index(drop=True)
    timestamp_index = pd.Index(frame["timestamp"].astype("int64"))
    full_index = pd.RangeIndex(start=int(timestamp_index[0]), stop=int(timestamp_index[-1]) + ONE_HOUR_MS, step=ONE_HOUR_MS)
    frame = frame.set_index("timestamp").reindex(full_index)

    gap_marker = frame["open"].isna()
    frame["gap_filled"] = gap_marker.astype(int)

    if gap_marker.any():
        gap_groups = (~gap_marker).cumsum()
        gap_sizes = gap_marker.groupby(gap_groups).sum()
        large_gap_groups = gap_sizes[gap_sizes > MAX_FORWARD_FILL_GAP].index
        if len(large_gap_groups) > 0:
            keep_mask = ~gap_groups.isin(large_gap_groups)
            frame = frame.loc[keep_mask]
            gap_marker = frame["open"].isna()

    frame[["open", "high", "low", "close", "volume", "close_time", "quote_volume", "trades", "taker_buy_volume", "taker_buy_quote", "ignore"]] = frame[["open", "high", "low", "close", "volume", "close_time", "quote_volume", "trades", "taker_buy_volume", "taker_buy_quote", "ignore"]].ffill(limit=MAX_FORWARD_FILL_GAP)
    frame = frame.dropna(subset=["open", "high", "low", "close", "volume"])
    frame = frame.reset_index(names="timestamp")

    frame = frame[(frame[["open", "high", "low", "close"]] > 0).all(axis=1)]
    frame = frame[frame["volume"] > 0]
    frame = frame[frame["high"] >= frame[["open", "close", "low"]].max(axis=1)]
    frame = frame[frame["low"] <= frame[["open", "close", "high"]].min(axis=1)]

    return frame.reset_index(drop=True)


def save_clean_data(frame: pd.DataFrame, output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(output_path, index=False)


def main() -> None:
    parser = argparse.ArgumentParser(description="Clean raw Binance data.")
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT, help="Path to the raw CSV file")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="Path for the cleaned CSV file")
    args = parser.parse_args()

    raw_frame = load_raw_data(args.input)
    clean_frame = clean_raw_data(raw_frame)
    save_clean_data(clean_frame, args.output)

    print(f"Saved {len(clean_frame):,} cleaned rows to {args.output}")


if __name__ == "__main__":
    main()