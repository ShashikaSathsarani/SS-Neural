"""Build an outcome-labeled dataset aligned with target/stop trading outcomes.

Labels are derived from simulated one-bar trade outcomes for long/short using:
- entry price mode (close or next_open)
- ATR-scaled target/stop distances
- intrabar conflict policy (pessimistic/optimistic/close)
- round-trip costs and minimum edge requirement

Final label:
- UP if long net return is best and above min edge
- DOWN if short net return is best and above min edge
- STEADY otherwise
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from feature_calculate import FEATURE_COLUMNS


DEFAULT_FEATURES = Path(__file__).resolve().parents[1] / "data" / "processed" / "btcusdt_1h_features_cleaned_labeled_dense.csv"
DEFAULT_RAW = Path(__file__).resolve().parents[1] / "data" / "raw" / "btcusdt_1h_cleaned.csv"
DEFAULT_OUTPUT = Path(__file__).resolve().parents[1] / "data" / "processed" / "btcusdt_1h_features_outcome_labeled_dense.csv"


def _resolve_exit(
    side: str,
    target: float,
    stop: float,
    next_high: float,
    next_low: float,
    next_close: float,
    intrabar_policy: str,
) -> float:
    if side == "UP":
        hit_target = next_high >= target
        hit_stop = next_low <= stop
        if hit_target and hit_stop:
            if intrabar_policy == "optimistic":
                return target
            if intrabar_policy == "pessimistic":
                return stop
            return next_close
        if hit_target:
            return target
        if hit_stop:
            return stop
        return next_close

    hit_target = next_low <= target
    hit_stop = next_high >= stop
    if hit_target and hit_stop:
        if intrabar_policy == "optimistic":
            return target
        if intrabar_policy == "pessimistic":
            return stop
        return next_close
    if hit_target:
        return target
    if hit_stop:
        return stop
    return next_close


def main() -> None:
    parser = argparse.ArgumentParser(description="Create target/stop-outcome labels aligned with trading objective.")
    parser.add_argument("--features-csv", type=Path, default=DEFAULT_FEATURES)
    parser.add_argument("--raw-csv", type=Path, default=DEFAULT_RAW)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--entry-mode", choices=["close", "next_open"], default="close")
    parser.add_argument("--intrabar-policy", choices=["pessimistic", "optimistic", "close"], default="pessimistic")
    parser.add_argument("--stop-multiplier", type=float, default=1.0)
    parser.add_argument("--target-multiplier", type=float, default=1.0)
    parser.add_argument("--fee-rate", type=float, default=0.0004)
    parser.add_argument("--slippage-rate", type=float, default=0.0002)
    parser.add_argument("--min-net-edge", type=float, default=0.0)
    args = parser.parse_args()

    features = pd.read_csv(args.features_csv)
    raw = pd.read_csv(args.raw_csv)

    needed_features = ["timestamp", *FEATURE_COLUMNS, "future_return", "atr_normalized"]
    missing_features = [c for c in needed_features if c not in features.columns]
    if missing_features:
        raise ValueError(f"Features CSV missing required columns: {missing_features}")

    needed_raw = ["timestamp", "open", "high", "low", "close"]
    missing_raw = [c for c in needed_raw if c not in raw.columns]
    if missing_raw:
        raise ValueError(f"Raw CSV missing required columns: {missing_raw}")

    f = features.copy()
    for c in needed_features:
        f[c] = pd.to_numeric(f[c], errors="coerce")
    f = f.dropna(subset=needed_features).sort_values("timestamp").drop_duplicates("timestamp", keep="last")

    r = raw.copy()
    for c in needed_raw:
        r[c] = pd.to_numeric(r[c], errors="coerce")
    r = r.dropna(subset=needed_raw).sort_values("timestamp").drop_duplicates("timestamp", keep="last")
    r["next_open"] = r["open"].shift(-1)
    r["next_high"] = r["high"].shift(-1)
    r["next_low"] = r["low"].shift(-1)
    r["next_close"] = r["close"].shift(-1)

    merged = f.merge(r[["timestamp", "close", "next_open", "next_high", "next_low", "next_close"]], on="timestamp", how="inner")
    merged = merged.dropna(subset=["close", "next_open", "next_high", "next_low", "next_close", "atr_normalized"]).reset_index(drop=True)

    total_side_cost = float(args.fee_rate) + float(args.slippage_rate)
    round_trip_cost = 2.0 * total_side_cost

    labels = []
    long_net_returns = []
    short_net_returns = []

    for _, row in merged.iterrows():
        entry = float(row["close"]) if args.entry_mode == "close" else float(row["next_open"])
        atr_norm = float(row["atr_normalized"])
        dist = float(args.target_multiplier) * atr_norm * entry
        stop_dist = float(args.stop_multiplier) * atr_norm * entry

        up_target = entry + dist
        up_stop = entry - stop_dist
        up_exit = _resolve_exit(
            side="UP",
            target=up_target,
            stop=up_stop,
            next_high=float(row["next_high"]),
            next_low=float(row["next_low"]),
            next_close=float(row["next_close"]),
            intrabar_policy=args.intrabar_policy,
        )
        up_gross = (up_exit - entry) / entry
        up_net = up_gross - round_trip_cost

        down_target = entry - dist
        down_stop = entry + stop_dist
        down_exit = _resolve_exit(
            side="DOWN",
            target=down_target,
            stop=down_stop,
            next_high=float(row["next_high"]),
            next_low=float(row["next_low"]),
            next_close=float(row["next_close"]),
            intrabar_policy=args.intrabar_policy,
        )
        down_gross = (entry - down_exit) / entry
        down_net = down_gross - round_trip_cost

        long_net_returns.append(float(up_net))
        short_net_returns.append(float(down_net))

        best = max(up_net, down_net)
        if best <= float(args.min_net_edge):
            labels.append("STEADY")
        elif up_net > down_net:
            labels.append("UP")
        elif down_net > up_net:
            labels.append("DOWN")
        else:
            labels.append("STEADY")

    merged["label"] = pd.Series(labels, dtype="string")
    merged["long_net_return"] = long_net_returns
    merged["short_net_return"] = short_net_returns

    keep_cols = ["timestamp", *FEATURE_COLUMNS, "future_return", "label", "long_net_return", "short_net_return"]
    out = merged[keep_cols].copy().sort_values("timestamp").reset_index(drop=True)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(args.output, index=False)

    counts = out["label"].value_counts()
    print(f"Saved outcome-labeled dataset to {args.output}")
    print(f"Rows: {len(out):,}")
    print("Label distribution:")
    for label in ["DOWN", "STEADY", "UP"]:
        print(f"  {label}: {int(counts.get(label, 0))}")


if __name__ == "__main__":
    main()
