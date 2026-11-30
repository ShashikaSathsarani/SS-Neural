
from pathlib import Path
import json

import numpy as np
import pandas as pd


# ==========================================================
# 1. FILE PATHS
# ==========================================================

PROJECT_ROOT = Path(__file__).resolve().parent.parent

CLEAN_FILE = (
    PROJECT_ROOT
    / "data"
    / "processed"
    / "btc_usdt_1h_clean.csv"
)

LABEL_FILE = (
    PROJECT_ROOT
    / "data"
    / "processed"
    / "btc_usdt_1h_labeled.csv"
)

OUTPUT_FILE = (
    PROJECT_ROOT
    / "data"
    / "processed"
    / "btc_usdt_1h_features.csv"
)

REPORT_FILE = (
    PROJECT_ROOT
    / "data"
    / "processed"
    / "feature_engineering_report.json"
)

HOUR = pd.Timedelta(hours=1)
WARMUP_HOURS = 200

MARKET_COLUMNS = [
    "open", "high", "low", "close",
    "volume", "quote_asset_volume",
    "number_of_trades",
    "taker_buy_base_volume",
    "taker_buy_quote_volume",
]


# ==========================================================
# 2. LOAD AND VALIDATE CLEANED MARKET DATA
# ==========================================================

def load_clean_data():
    if not CLEAN_FILE.exists():
        raise FileNotFoundError(
            f"Cleaned market file not found: {CLEAN_FILE}"
        )

    df = pd.read_csv(CLEAN_FILE)

    required = ["timestamp"] + MARKET_COLUMNS
    missing = [c for c in required if c not in df.columns]

    if missing:
        raise ValueError(
            f"Missing columns in cleaned data: {missing}"
        )

    # Future-derived information must never enter
    # the feature calculation.
    forbidden = {"target", "next_hour_return"}
    found = forbidden.intersection(df.columns)

    if found:
        raise ValueError(
            f"Future-derived columns in cleaned data: {found}"
        )

    df["timestamp"] = pd.to_datetime(
        df["timestamp"],
        utc=True,
        errors="raise",
    )

    df = df.sort_values("timestamp").reset_index(drop=True)

    if df.empty:
        raise ValueError("Cleaned dataset is empty.")

    if df["timestamp"].isna().any():
        raise ValueError("Invalid timestamps detected.")

    if df["timestamp"].duplicated().any():
        raise ValueError("Duplicate timestamps detected.")

    for col in MARKET_COLUMNS:
        df[col] = pd.to_numeric(
            df[col],
            errors="raise",
        )

    if not np.isfinite(
        df[MARKET_COLUMNS].to_numpy(dtype=float)
    ).all():
        raise ValueError("Non-finite market values detected.")

    price_cols = ["open", "high", "low", "close"]

    if (df[price_cols] <= 0).any().any():
        raise ValueError("Nonpositive prices detected.")

    activity_cols = [
        c for c in MARKET_COLUMNS
        if c not in price_cols
    ]

    if (df[activity_cols] < 0).any().any():
        raise ValueError(
            "Negative volume or trade values detected."
        )

    return df


# ==========================================================
# 3. LOAD AND VALIDATE STAGE 3 LABELS
# ==========================================================

def load_labels():
    if not LABEL_FILE.exists():
        raise FileNotFoundError(
            f"Stage 3 label file not found: {LABEL_FILE}"
        )

    labels = pd.read_csv(
        LABEL_FILE,
        usecols=[
            "timestamp",
            "target",
            "next_hour_return",
        ],
    )

    labels["timestamp"] = pd.to_datetime(
        labels["timestamp"],
        utc=True,
        errors="raise",
    )

    if labels["timestamp"].isna().any():
        raise ValueError("Invalid label timestamps.")

    if labels["timestamp"].duplicated().any():
        raise ValueError("Duplicate label timestamps.")

    labels["target"] = pd.to_numeric(
        labels["target"],
        errors="raise",
    )

    labels["next_hour_return"] = pd.to_numeric(
        labels["next_hour_return"],
        errors="raise",
    )

    if labels[["target", "next_hour_return"]].isna().any().any():
        raise ValueError("Missing values in Stage 3 labels.")

    if not labels["target"].isin([0, 1]).all():
        raise ValueError("Targets must be binary.")

    if not np.isfinite(
        labels["next_hour_return"].to_numpy(dtype=float)
    ).all():
        raise ValueError("Non-finite next-hour returns.")

    expected_target = (
        labels["next_hour_return"] > 0
    ).astype(int)

    if not labels["target"].eq(expected_target).all():
        raise ValueError(
            "Stage 3 targets do not match next-hour returns."
        )

    return labels


# ==========================================================
# 4. IDENTIFY CONTINUOUS HOURLY SEGMENTS
# ==========================================================

def add_segment_ids(df):
    is_new_segment = (
        df["timestamp"].diff().ne(HOUR)
    )

    df["segment_id"] = is_new_segment.cumsum()

    df["hours_in_segment"] = (
        df.groupby("segment_id").cumcount() + 1
    )

    return df


# ==========================================================
# 5. HELPER FUNCTIONS
# ==========================================================

def safe_divide(numerator, denominator):
    return numerator / denominator.replace(0, np.nan)


def rsi(series, period=14):
    change = series.diff()

    gains = change.clip(lower=0)
    losses = -change.clip(upper=0)

    avg_gain = gains.ewm(
        alpha=1 / period,
        adjust=False,
        min_periods=period,
    ).mean()

    avg_loss = losses.ewm(
        alpha=1 / period,
        adjust=False,
        min_periods=period,
    ).mean()

    rs = safe_divide(avg_gain, avg_loss)
    result = 100 - (100 / (1 + rs))

    result = result.mask(
        (avg_loss == 0) & (avg_gain > 0),
        100,
    )

    result = result.mask(
        (avg_gain == 0) & (avg_loss > 0),
        0,
    )

    result = result.mask(
        (avg_gain == 0) & (avg_loss == 0),
        50,
    )

    return result


# ==========================================================
# 6. ENGINEER FEATURES WITHIN ONE CONTINUOUS SEGMENT
# ==========================================================

def engineer_segment(g):
    g = g.copy()

    o = g["open"]
    h = g["high"]
    l = g["low"]
    c = g["close"]
    v = g["volume"]

    # ------------------------------------------------------
    # A. PRICE MOMENTUM
    # ------------------------------------------------------

    g["return_1h"] = c.pct_change(fill_method=None)

    g["return_3h"] = c.pct_change(
        periods=3,
        fill_method=None,
    )

    g["return_6h"] = c.pct_change(
        periods=6,
        fill_method=None,
    )

    g["return_12h"] = c.pct_change(
        periods=12,
        fill_method=None,
    )

    g["return_24h"] = c.pct_change(
        periods=24,
        fill_method=None,
    )

    g["rsi_14"] = rsi(c, 14)

    ema_12 = c.ewm(
        span=12,
        adjust=False,
        min_periods=12,
    ).mean()

    ema_26 = c.ewm(
        span=26,
        adjust=False,
        min_periods=26,
    ).mean()

    macd = ema_12 - ema_26

    macd_signal = macd.ewm(
        span=9,
        adjust=False,
        min_periods=9,
    ).mean()

    g["macd_pct"] = macd / c
    g["macd_signal_pct"] = macd_signal / c
    g["macd_hist_pct"] = (macd - macd_signal) / c

    # ------------------------------------------------------
    # B. TREND
    # ------------------------------------------------------

    for period in [10, 20, 50, 200]:
        sma = c.rolling(
            period,
            min_periods=period,
        ).mean()

        ema = c.ewm(
            span=period,
            adjust=False,
            min_periods=period,
        ).mean()

        g[f"close_sma_{period}_dist"] = (
            c / sma - 1
        )

        g[f"close_ema_{period}_dist"] = (
            c / ema - 1
        )

    ema_50 = c.ewm(
        span=50,
        adjust=False,
        min_periods=50,
    ).mean()

    ema_200 = c.ewm(
        span=200,
        adjust=False,
        min_periods=200,
    ).mean()

    g["ema_50_200_spread"] = (
        ema_50 / ema_200 - 1
    )

    # ------------------------------------------------------
    # C. VOLATILITY
    # ------------------------------------------------------

    for period in [6, 24, 72]:
        g[f"volatility_{period}h"] = (
            g["return_1h"]
            .rolling(
                period,
                min_periods=period,
            )
            .std()
        )

    previous_close = c.shift(1)

    true_range = pd.concat(
        [
            h - l,
            (h - previous_close).abs(),
            (l - previous_close).abs(),
        ],
        axis=1,
    ).max(axis=1)

    atr_14 = true_range.rolling(
        14,
        min_periods=14,
    ).mean()

    g["atr_14_pct"] = atr_14 / c

    bb_middle = c.rolling(
        20,
        min_periods=20,
    ).mean()

    bb_std = c.rolling(
        20,
        min_periods=20,
    ).std()

    bb_upper = bb_middle + 2 * bb_std
    bb_lower = bb_middle - 2 * bb_std

    g["bollinger_width_20"] = (
        bb_upper - bb_lower
    ) / bb_middle

    g["bollinger_position_20"] = safe_divide(
        c - bb_lower,
        bb_upper - bb_lower,
    )

    # ------------------------------------------------------
    # D. VOLUME AND MARKET PARTICIPATION
    # ------------------------------------------------------

    volume_mean_24 = v.rolling(
        24,
        min_periods=24,
    ).mean()

    g["relative_volume_24h"] = safe_divide(
        v,
        volume_mean_24,
    )

    g["volume_change_1h"] = v.pct_change(
        fill_method=None
    )

    trades_mean_24 = (
        g["number_of_trades"]
        .rolling(
            24,
            min_periods=24,
        )
        .mean()
    )

    g["relative_trades_24h"] = safe_divide(
        g["number_of_trades"],
        trades_mean_24,
    )

    g["taker_buy_ratio"] = safe_divide(
        g["taker_buy_base_volume"],
        v,
    )

    g["taker_buy_imbalance"] = (
        2 * g["taker_buy_ratio"] - 1
    )

    g["average_trade_size"] = safe_divide(
        v,
        g["number_of_trades"],
    )

    # ------------------------------------------------------
    # E. CANDLE STRUCTURE
    # ------------------------------------------------------

    candle_range = h - l

    g["candle_body_pct"] = (
        c - o
    ) / o

    g["candle_range_pct"] = (
        h - l
    ) / o

    g["upper_wick_ratio"] = safe_divide(
        h - pd.concat(
            [o, c],
            axis=1,
        ).max(axis=1),
        candle_range,
    )

    g["lower_wick_ratio"] = safe_divide(
        pd.concat(
            [o, c],
            axis=1,
        ).min(axis=1) - l,
        candle_range,
    )

    g["close_location"] = safe_divide(
        c - l,
        candle_range,
    )

    return g


# ==========================================================
# 7. MAIN PROCESS
# ==========================================================

def main():
    # STEP 1: Load complete cleaned market history.
    df = load_clean_data()
    labels = load_labels()

    input_rows = len(df)

    print("Cleaned market rows:", input_rows)
    print("Stage 3 labeled rows:", len(labels))

    # STEP 2: Detect gaps using cleaned candles.
    df = add_segment_ids(df)

    segment_lengths = df.groupby("segment_id").size()

    print("Continuous segments:", len(segment_lengths))
    print("Largest segment:", segment_lengths.max())

    # STEP 3: Engineer features BEFORE joining labels.
    feature_frames = []

    for _, segment in df.groupby(
        "segment_id",
        sort=False,
    ):
        feature_frames.append(
            engineer_segment(segment)
        )

    df = pd.concat(
        feature_frames,
        ignore_index=True,
    )

    # Identify the 35 engineered features.
    original_columns = (
        set(MARKET_COLUMNS)
        | {
            "timestamp",
            "segment_id",
            "hours_in_segment",
        }
    )

    feature_columns = [
        col for col in df.columns
        if col not in original_columns
    ]

    if len(feature_columns) != 35:
        raise ValueError(
            "Expected 35 engineered features, "
            f"found {len(feature_columns)}."
        )

    if {"target", "next_hour_return"}.intersection(
        feature_columns
    ):
        raise ValueError(
            "Future-derived columns entered feature list."
        )

    df[feature_columns] = df[
        feature_columns
    ].replace(
        [np.inf, -np.inf],
        np.nan,
    )

    # STEP 4: Check target continuity using cleaned data.
    next_is_consecutive = (
        df["timestamp"].shift(-1) - df["timestamp"]
        == HOUR
    )

    # STEP 5: Join Stage 3 labels AFTER feature calculation.
    df = df.merge(
        labels,
        on="timestamp",
        how="left",
        validate="one_to_one",
        indicator=True,
    )

    matched_labels = int(
        (df["_merge"] == "both").sum()
    )

    unmatched_market_rows = int(
        (df["_merge"] == "left_only").sum()
    )

    if matched_labels != len(labels):
        raise ValueError(
            "Some Stage 3 labels did not match cleaned candles."
        )

    # A label must correspond to an actual next-hour candle.
    if (
        df["target"].notna() & ~next_is_consecutive
    ).any():
        raise ValueError(
            "A label crosses a missing-hour boundary."
        )

    # Independently verify label returns from cleaned prices.
    expected_returns = (
        df["close"].shift(-1) / df["close"] - 1
    )

    labeled_mask = df["target"].notna()

    if not np.allclose(
        df.loc[labeled_mask, "next_hour_return"],
        expected_returns.loc[labeled_mask],
        rtol=1e-9,
        atol=1e-12,
    ):
        raise ValueError(
            "Stage 3 returns do not match cleaned prices."
        )

    df = df.drop(columns=["_merge"])

    # STEP 6: Apply warm-up and feature validity filters.
    enough_history = (
        df["hours_in_segment"] >= WARMUP_HOURS
    )

    valid_target = (
        df["target"].notna()
        & next_is_consecutive
    )

    complete_features = (
        df[feature_columns].notna().all(axis=1)
    )

    accepted = (
        enough_history
        & valid_target
        & complete_features
    )

    output = df.loc[accepted].copy()

    if output.empty:
        raise RuntimeError(
            "No usable rows remain after filtering."
        )

    output["target"] = output["target"].astype(int)

    # Preserve market columns and labels for later analysis,
    # but remove segment bookkeeping columns.
    output = output.drop(
        columns=[
            "segment_id",
            "hours_in_segment",
        ]
    )

    output = output.sort_values(
        "timestamp"
    ).reset_index(drop=True)

    # Final integrity checks.
    if output["timestamp"].duplicated().any():
        raise ValueError(
            "Duplicate timestamps in final output."
        )

    if output[feature_columns].isna().any().any():
        raise ValueError(
            "Missing feature values in final output."
        )

    if not np.isfinite(
        output[feature_columns].to_numpy(dtype=float)
    ).all():
        raise ValueError(
            "Non-finite feature values in final output."
        )

    if not output["target"].isin([0, 1]).all():
        raise ValueError("Invalid binary targets.")

    # STEP 7: Save dataset and detailed report.
    OUTPUT_FILE.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    output.to_csv(
        OUTPUT_FILE,
        index=False,
    )

    report = {
        "input_source": str(CLEAN_FILE),
        "label_source": str(LABEL_FILE),
        "input_rows": int(input_rows),
        "stage_3_label_rows": int(len(labels)),
        "matched_label_rows": matched_labels,
        "unmatched_market_rows": unmatched_market_rows,
        "output_rows": int(len(output)),
        "removed_rows": int(input_rows - len(output)),
        "continuous_segments": int(
            len(segment_lengths)
        ),
        "largest_segment": int(
            segment_lengths.max()
        ),
        "warmup_hours": WARMUP_HOURS,
        "rows_failing_warmup": int(
            (~enough_history).sum()
        ),
        "rows_without_valid_target": int(
            (~valid_target).sum()
        ),
        "rows_with_incomplete_features": int(
            (~complete_features).sum()
        ),
        "feature_count": int(
            len(feature_columns)
        ),
        "feature_columns": feature_columns,
        "target_balance": {
            str(int(k)): int(v)
            for k, v in output["target"]
            .value_counts()
            .items()
        },
        "first_timestamp": str(
            output["timestamp"].min()
        ),
        "last_timestamp": str(
            output["timestamp"].max()
        ),
        "note": (
            "Exclusion reason counts overlap. "
            "Features were calculated from cleaned "
            "market data before labels were merged."
        ),
    }

    with open(
        REPORT_FILE,
        "w",
        encoding="utf-8",
    ) as file:
        json.dump(
            report,
            file,
            indent=4,
        )

    print("\nUPDATED FEATURE ENGINEERING SUMMARY")
    print("-" * 45)
    print("Cleaned market rows:", input_rows)
    print("Stage 3 labeled rows:", len(labels))
    print("Matched labels:", matched_labels)
    print("Market rows without labels:", unmatched_market_rows)
    print("Continuous segments:", len(segment_lengths))
    print("Largest segment:", segment_lengths.max())
    print("Warm-up failures:", int((~enough_history).sum()))
    print("Invalid/missing targets:", int((~valid_target).sum()))
    print(
        "Incomplete feature rows:",
        int((~complete_features).sum()),
    )
    print("Output rows:", len(output))
    print("Removed rows:", input_rows - len(output))
    print("Engineered features:", len(feature_columns))
    print(
        "Missing feature values:",
        int(output[feature_columns].isna().sum().sum()),
    )

    print("\nTarget distribution:")
    print(
        output["target"]
        .value_counts()
        .sort_index()
    )

    print("\nOutput:", OUTPUT_FILE)
    print("Report:", REPORT_FILE)


if __name__ == "__main__":
    main()
