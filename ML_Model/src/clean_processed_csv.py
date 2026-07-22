"""Clean processed feature CSV for training.

This script removes rows that are not training-ready, mainly warmup rows
with missing feature values from rolling indicators.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from feature_calculate import FEATURE_COLUMNS


DEFAULT_INPUT = Path("data/processed/btcusdt_1h_features_cleaned_labeled.csv")
DEFAULT_OUTPUT = Path("data/processed/btcusdt_1h_features_cleaned_labeled_dense.csv")


def clean_processed_frame(frame: pd.DataFrame) -> pd.DataFrame:
    required_columns = ["timestamp", *FEATURE_COLUMNS, "future_return", "label"]
    missing = [column for column in required_columns if column not in frame.columns]
    if missing:
        raise ValueError(f"Processed CSV is missing required columns: {missing}")

    cleaned = frame.copy()
    cleaned["timestamp"] = pd.to_numeric(cleaned["timestamp"], errors="coerce")

    numeric_columns = [*FEATURE_COLUMNS, "future_return"]
    for column in numeric_columns:
        cleaned[column] = pd.to_numeric(cleaned[column], errors="coerce")

    cleaned["label"] = cleaned["label"].astype("string")

    # Keep the latest row for duplicated timestamps and enforce chronological order.
    cleaned = cleaned.drop_duplicates(subset=["timestamp"], keep="last")
    cleaned = cleaned.sort_values("timestamp").reset_index(drop=True)

    cleaned = cleaned.dropna(subset=required_columns).reset_index(drop=True)
    cleaned = cleaned[cleaned["label"].isin(["DOWN", "STEADY", "UP"])].reset_index(drop=True)

    cleaned["timestamp"] = cleaned["timestamp"].astype("int64")
    return cleaned[required_columns]


def main() -> None:
    parser = argparse.ArgumentParser(description="Clean processed features CSV for model training.")
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT, help="Path to processed features CSV")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="Path to save cleaned CSV")
    args = parser.parse_args()

    if not args.input.exists():
        raise FileNotFoundError(f"Input CSV not found: {args.input}")

    frame = pd.read_csv(args.input)
    before_rows = len(frame)

    cleaned = clean_processed_frame(frame)
    after_rows = len(cleaned)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    cleaned.to_csv(args.output, index=False)

    dropped = before_rows - after_rows
    print(f"Input rows : {before_rows:,}")
    print(f"Output rows: {after_rows:,}")
    print(f"Dropped    : {dropped:,}")
    print(f"Saved cleaned CSV to {args.output}")


if __name__ == "__main__":
    main()
