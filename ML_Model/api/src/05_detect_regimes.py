
"""
Stage 5: Market Regime Detection

Research:
Market-Regime-Aware Adaptive Feature Selection for
Hourly Bitcoin Price Direction Prediction.

This stage:
1. Loads the Stage 4 feature dataset.
2. Identifies Bull/Bear market trends.
3. Prepares volatility values for regime classification.
4. Saves a CSV and JSON report.

IMPORTANT:
The 75th percentile volatility threshold is NOT calculated
from the entire dataset.

It must be fitted using training data only in Stage 6.
"""

from pathlib import Path
import json

import numpy as np
import pandas as pd


# ============================================================
# 1. PROJECT PATHS
# ============================================================

PROJECT_ROOT = Path(__file__).resolve().parent.parent

INPUT_FILE = (
    PROJECT_ROOT
    / "data"
    / "processed"
    / "btc_usdt_1h_features.csv"
)

OUTPUT_FILE = (
    PROJECT_ROOT
    / "data"
    / "processed"
    / "btc_usdt_1h_regime_inputs.csv"
)

REPORT_FILE = (
    PROJECT_ROOT
    / "data"
    / "processed"
    / "regime_detection_report.json"
)


# ============================================================
# 2. REGIME DEFINITIONS
# ============================================================

REGIME_NAMES = {
    0: "Bear_LowVol",
    1: "Bear_HighVol",
    2: "Bull_LowVol",
    3: "Bull_HighVol",
}

VOLATILITY_PERCENTILE = 0.75


# ============================================================
# 3. PREPARE BULLISH / BEARISH TREND
# ============================================================

def prepare_regime_inputs(df):
    """
    Identify the market trend.

    trend_flag:
        0 = Bear
        1 = Bull

    Uses only existing Stage 4 features.
    """

    df = df.copy()

    required_columns = [
        "timestamp",
        "ema_50_200_spread",
        "volatility_24h",
        "target",
    ]

    missing_columns = [
        col for col in required_columns
        if col not in df.columns
    ]

    if missing_columns:
        raise ValueError(
            f"Missing required columns: {missing_columns}"
        )

    # Convert timestamp to datetime.
    df["timestamp"] = pd.to_datetime(
        df["timestamp"],
        utc=True,
        errors="raise"
    )

    # Sort chronologically.
    df = df.sort_values("timestamp").reset_index(drop=True)

    # Prevent duplicate timestamps.
    if df["timestamp"].duplicated().any():
        raise ValueError("Duplicate timestamps found.")

    # Validate the required numeric features.
    for column in [
        "ema_50_200_spread",
        "volatility_24h",
    ]:
        df[column] = pd.to_numeric(
            df[column],
            errors="raise"
        )

        if not np.isfinite(df[column].to_numpy()).all():
            raise ValueError(
                f"Invalid or missing values in {column}"
            )

    if (df["volatility_24h"] < 0).any():
        raise ValueError(
            "Volatility cannot be negative."
        )

    # EMA50 >= EMA200 means Bull.
    # EMA50 < EMA200 means Bear.
    #
    # Stage 4 already calculated:
    # ema_50_200_spread = EMA50 / EMA200 - 1

    df["trend_flag"] = (
        df["ema_50_200_spread"] >= 0
    ).astype(int)

    df["trend_label"] = df["trend_flag"].map({
        0: "Bear",
        1: "Bull",
    })

    return df


# ============================================================
# 4. FIT VOLATILITY THRESHOLD (TRAINING DATA ONLY)
# ============================================================

def fit_volatility_threshold(
    train_df,
    percentile=VOLATILITY_PERCENTILE
):
    """
    Calculate the volatility threshold using training data.

    IMPORTANT:
    Never pass the full dataset or test dataset here.

    Example:
        threshold = fit_volatility_threshold(train_df)
    """

    if not 0 < percentile < 1:
        raise ValueError(
            "Percentile must be between 0 and 1."
        )

    if train_df.empty:
        raise ValueError(
            "Training dataset is empty."
        )

    values = pd.to_numeric(
        train_df["volatility_24h"],
        errors="raise"
    )

    if not np.isfinite(values.to_numpy()).all():
        raise ValueError(
            "Training volatility contains invalid values."
        )

    threshold = values.quantile(percentile)

    return float(threshold)


# ============================================================
# 5. ASSIGN FOUR MARKET REGIMES
# ============================================================

def assign_regimes(df, threshold):
    """
    Assign the four market regimes using a threshold
    that was fitted on training data only.

    Regime ID = 2 * trend_flag + volatility_flag

    0 = Bear_LowVol
    1 = Bear_HighVol
    2 = Bull_LowVol
    3 = Bull_HighVol
    """

    df = df.copy()

    if not np.isfinite(threshold) or threshold < 0:
        raise ValueError(
            "Invalid volatility threshold."
        )

    if "trend_flag" not in df.columns:
        raise ValueError(
            "Run prepare_regime_inputs() first."
        )

    # High volatility: >= training threshold.
    df["volatility_flag"] = (
        df["volatility_24h"] >= threshold
    ).astype(int)

    # Combine trend and volatility.
    df["regime_id"] = (
        2 * df["trend_flag"]
        + df["volatility_flag"]
    )

    df["regime_label"] = (
        df["regime_id"].map(REGIME_NAMES)
    )

    return df


# ============================================================
# 6. CREATE STAGE 5 REPORT
# ============================================================

def create_report(original_df, prepared_df):
    """
    Summarize Stage 5 preparation.
    """

    bull_count = int(
        (prepared_df["trend_flag"] == 1).sum()
    )

    bear_count = int(
        (prepared_df["trend_flag"] == 0).sum()
    )

    total = len(prepared_df)

    report = {
        "stage": 5,
        "description": "Market regime preparation",
        "input_rows": int(len(original_df)),
        "output_rows": int(total),
        "bullish_hours": bull_count,
        "bearish_hours": bear_count,
        "bullish_percentage": round(
            bull_count / total * 100, 3
        ) if total else 0,
        "bearish_percentage": round(
            bear_count / total * 100, 3
        ) if total else 0,
        "trend_rule": (
            "Bull if EMA50 / EMA200 - 1 >= 0; "
            "otherwise Bear"
        ),
        "volatility_feature": "volatility_24h",
        "volatility_percentile": VOLATILITY_PERCENTILE,
        "volatility_threshold": None,
        "four_regimes_assigned": False,
        "reason": (
            "The volatility threshold must be fitted "
            "on training data only during Stage 6."
        ),
        "regime_mapping": REGIME_NAMES,
    }

    return report


# ============================================================
# 7. MAIN FUNCTION
# ============================================================

def main():

    print("\nSTAGE 5 - MARKET REGIME PREPARATION")
    print("------------------------------------------")

    print(f"Project root: {PROJECT_ROOT}")
    print(f"Input file: {INPUT_FILE}")

    # Check input file.
    if not INPUT_FILE.exists():
        raise FileNotFoundError(
            f"Stage 4 dataset not found:\n{INPUT_FILE}"
        )

    # Load Stage 4 features.
    original_df = pd.read_csv(INPUT_FILE)

    print(f"Input rows: {len(original_df)}")

    # Prepare Bull/Bear trends.
    prepared_df = prepare_regime_inputs(original_df)

    # Create output directory.
    OUTPUT_FILE.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    # Save prepared dataset.
    prepared_df.to_csv(
        OUTPUT_FILE,
        index=False
    )

    # Create report.
    report = create_report(
        original_df,
        prepared_df
    )

    # Save report.
    REPORT_FILE.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    with open(REPORT_FILE, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=4)

    # Display summary.
    print(f"Output rows: {len(prepared_df)}")
    print(f"Bullish hours: {report['bullish_hours']}")
    print(f"Bearish hours: {report['bearish_hours']}")

    print("\nVolatility threshold: NOT FITTED")
    print("Reason: Waiting for Stage 6 training split.")

    print("\nFiles successfully created:")
    print(f"CSV: {OUTPUT_FILE}")
    print(f"JSON: {REPORT_FILE}")

    print("\nSTAGE 5 COMPLETED SUCCESSFULLY")


# ============================================================
# 8. RUN SCRIPT
# ============================================================

if __name__ == "__main__":
    main()
