"""Chronological holdout backtest with PnL for the BTC direction model.

The backtest uses:
- classifier direction + confidence threshold
- regressor predicted return for target
- ATR-normalized stop distance
- fee/slippage costs on entry and exit
- holdout-only period to avoid tuning leakage
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.calibration import CalibratedClassifierCV

from feature_calculate import FEATURE_COLUMNS, build_labels_from_future_return


DEFAULT_FEATURES = Path(__file__).resolve().parents[1] / "data" / "processed" / "btcusdt_1h_features_cleaned_labeled_dense.csv"
DEFAULT_RAW = Path(__file__).resolve().parents[1] / "data" / "raw" / "btcusdt_1h_cleaned.csv"
DEFAULT_MODELS = Path(__file__).resolve().parents[1] / "models"


LABEL_TO_STR = {0: "DOWN", 1: "STEADY", 2: "UP"}


def _find_latest_model_dir(models_dir: Path) -> Path:
    candidates = [p for p in models_dir.glob("model_*") if p.is_dir()]
    if not candidates:
        raise FileNotFoundError(f"No model_* directories in {models_dir}")
    return max(candidates, key=lambda p: p.stat().st_mtime)


def _load_metadata(model_dir: Path) -> dict:
    path = model_dir / "metadata.json"
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf8"))


def _prepare_frames(features_csv: Path, raw_csv: Path, active_features: list[str], holdout_days: int) -> pd.DataFrame:
    features = pd.read_csv(features_csv)
    raw = pd.read_csv(raw_csv)

    needed_feature_cols = ["timestamp", "atr_normalized", *active_features]
    missing = [c for c in needed_feature_cols if c not in features.columns]
    if missing:
        raise RuntimeError(f"Features CSV missing required columns: {missing}")

    needed_raw_cols = ["timestamp", "open", "high", "low", "close"]
    raw_missing = [c for c in needed_raw_cols if c not in raw.columns]
    if raw_missing:
        raise RuntimeError(f"Raw CSV missing required columns: {raw_missing}")

    for c in needed_feature_cols:
        features[c] = pd.to_numeric(features[c], errors="coerce")
    for c in needed_raw_cols:
        raw[c] = pd.to_numeric(raw[c], errors="coerce")

    features = features.dropna(subset=needed_feature_cols).sort_values("timestamp").reset_index(drop=True)
    raw = raw.dropna(subset=needed_raw_cols).sort_values("timestamp").reset_index(drop=True)

    raw = raw.drop_duplicates(subset=["timestamp"], keep="last").reset_index(drop=True)
    raw["next_open"] = raw["open"].shift(-1)
    raw["next_high"] = raw["high"].shift(-1)
    raw["next_low"] = raw["low"].shift(-1)
    raw["next_close"] = raw["close"].shift(-1)

    holdout_cut = features["timestamp"].max() - (holdout_days * 24 * 60 * 60 * 1000)
    holdout_features = features[features["timestamp"] > holdout_cut].reset_index(drop=True)

    merged = holdout_features.merge(raw, on="timestamp", how="inner")
    merged = merged.dropna(subset=["next_open", "next_high", "next_low", "next_close"]).reset_index(drop=True)
    return merged


def _prepare_calibration_slice(
    features_csv: Path,
    active_features: list[str],
    holdout_days: int,
    calibration_days: int,
    label_mode: str,
    k: float,
    fixed_threshold: float,
    label_round_trip_cost: float,
    label_min_edge: float,
) -> pd.DataFrame:
    features = pd.read_csv(features_csv)

    required = ["timestamp", "future_return", "atr_normalized", *active_features]
    missing = [c for c in required if c not in features.columns]
    if missing:
        raise RuntimeError(f"Features CSV missing required calibration columns: {missing}")

    for c in required:
        features[c] = pd.to_numeric(features[c], errors="coerce")

    features = features.dropna(subset=required).sort_values("timestamp").reset_index(drop=True)
    features = build_labels_from_future_return(
        features,
        label_mode=label_mode,
        fixed_threshold=fixed_threshold,
        k=k,
        label_round_trip_cost=label_round_trip_cost,
        label_min_edge=label_min_edge,
    )

    holdout_cut = features["timestamp"].max() - (holdout_days * 24 * 60 * 60 * 1000)
    trainval = features[features["timestamp"] <= holdout_cut].reset_index(drop=True)
    if trainval.empty:
        raise RuntimeError("Calibration trainval slice is empty")

    calib_cut = trainval["timestamp"].max() - (calibration_days * 24 * 60 * 60 * 1000)
    calib = trainval[trainval["timestamp"] > calib_cut].reset_index(drop=True)
    if calib.empty:
        raise RuntimeError("Calibration slice is empty. Reduce --calibration-days.")
    return calib


def _resolve_exit(
    side: str,
    target: float,
    stop: float,
    next_high: float,
    next_low: float,
    next_close: float,
    intrabar_policy: str,
) -> tuple[float, str]:
    if side == "UP":
        hit_target = next_high >= target
        hit_stop = next_low <= stop
        if hit_target and hit_stop:
            if intrabar_policy == "optimistic":
                return target, "target_hit_first"
            if intrabar_policy == "pessimistic":
                return stop, "stop_hit_first"
            return next_close, "both_hit_mark_to_close"
        if hit_target:
            return target, "target_hit"
        if hit_stop:
            return stop, "stop_hit"
        return next_close, "time_exit"

    hit_target = next_low <= target
    hit_stop = next_high >= stop
    if hit_target and hit_stop:
        if intrabar_policy == "optimistic":
            return target, "target_hit_first"
        if intrabar_policy == "pessimistic":
            return stop, "stop_hit_first"
        return next_close, "both_hit_mark_to_close"
    if hit_target:
        return target, "target_hit"
    if hit_stop:
        return stop, "stop_hit"
    return next_close, "time_exit"


def _confidence_bucket(conf: float) -> str:
    lo = np.floor(conf * 10) / 10
    hi = min(lo + 0.1, 1.0)
    return f"{lo:.1f}-{hi:.1f}"


def main() -> None:
    parser = argparse.ArgumentParser(description="Realistic holdout backtest with PnL.")
    parser.add_argument("--features-csv", type=Path, default=DEFAULT_FEATURES)
    parser.add_argument("--raw-csv", type=Path, default=DEFAULT_RAW)
    parser.add_argument("--models-dir", type=Path, default=DEFAULT_MODELS)
    parser.add_argument("--model-dir", type=Path, default=None)
    parser.add_argument("--holdout-days", type=int, default=60)
    parser.add_argument("--confidence-threshold", type=float, default=0.50)
    parser.add_argument("--stop-multiplier", type=float, default=1.0)
    parser.add_argument("--fee-rate", type=float, default=0.0004, help="Per-side fee rate")
    parser.add_argument("--slippage-rate", type=float, default=0.0002, help="Per-side slippage estimate")
    parser.add_argument(
        "--entry-mode",
        choices=["close", "next_open"],
        default="close",
        help="Entry price source for execution alignment checks",
    )
    parser.add_argument(
        "--min-pred-return",
        type=float,
        default=0.0,
        help="Minimum absolute predicted return required to take a trade",
    )
    parser.add_argument("--intrabar-policy", choices=["pessimistic", "optimistic", "close"], default="pessimistic")
    parser.add_argument("--use-calibration", action="store_true", help="Use calibrated probabilities for confidence gating")
    parser.add_argument("--calibration-days", type=int, default=30)
    parser.add_argument("--calibration-method", choices=["isotonic", "sigmoid"], default="isotonic")
    parser.add_argument("--include-trades", action="store_true", help="Include per-trade records in output JSON")
    parser.add_argument("--output", type=Path, default=Path("AI_Trading_Bot/ML_Model/models/backtest_report.json"))
    args = parser.parse_args()

    model_dir = args.model_dir if args.model_dir else _find_latest_model_dir(args.models_dir)
    metadata = _load_metadata(model_dir)

    active_features = metadata.get("active_features") if isinstance(metadata.get("active_features"), list) else FEATURE_COLUMNS

    frame = _prepare_frames(args.features_csv, args.raw_csv, active_features, args.holdout_days)
    if frame.empty:
        raise RuntimeError("No rows available for holdout backtest after alignment")

    clf = joblib.load(model_dir / "classifier.joblib")
    reg = joblib.load(model_dir / "regressor.joblib")

    if args.use_calibration:
        label_mode = str(metadata.get("label_mode", "fixed"))
        k = float(metadata.get("k", 0.5))
        fixed_threshold = float(metadata.get("fixed_threshold", 0.003))
        label_round_trip_cost = float(metadata.get("label_round_trip_cost", 0.0012))
        label_min_edge = float(metadata.get("label_min_edge", 0.0003))
        calib = _prepare_calibration_slice(
            features_csv=args.features_csv,
            active_features=active_features,
            holdout_days=args.holdout_days,
            calibration_days=args.calibration_days,
            label_mode=label_mode,
            k=k,
            fixed_threshold=fixed_threshold,
            label_round_trip_cost=label_round_trip_cost,
            label_min_edge=label_min_edge,
        )
        X_calib = calib[active_features].astype(float)
        y_calib = calib["label"].map({"DOWN": 0, "STEADY": 1, "UP": 2}).astype(int)

        try:
            from sklearn.frozen import FrozenEstimator

            calibrated = CalibratedClassifierCV(
                estimator=FrozenEstimator(clf),
                method=args.calibration_method,
                cv=None,
            )
            calibrated.fit(X_calib, y_calib)
            clf = calibrated
        except Exception:
            calibrated = CalibratedClassifierCV(estimator=clf, method=args.calibration_method, cv=3)
            calibrated.fit(X_calib, y_calib)
            clf = calibrated

    X = frame[active_features].astype(float)
    pred_labels = clf.predict(X)
    proba = clf.predict_proba(X)
    pred_returns = reg.predict(X)

    total_side_cost = args.fee_rate + args.slippage_rate
    round_trip_cost = 2.0 * total_side_cost

    trades = []
    hourly_returns = []
    skipped = {"steady": 0, "low_conf": 0, "low_pred_return": 0, "contradictory_target": 0}

    for i in range(len(frame)):
        row = frame.iloc[i]
        label_idx = int(pred_labels[i])
        label = LABEL_TO_STR.get(label_idx, str(label_idx))
        confidence = float(np.max(proba[i]))

        if label == "STEADY":
            skipped["steady"] += 1
            hourly_returns.append(0.0)
            continue
        if confidence < args.confidence_threshold:
            skipped["low_conf"] += 1
            hourly_returns.append(0.0)
            continue

        entry = float(row["close"]) if args.entry_mode == "close" else float(row["next_open"])
        atr_norm = float(row["atr_normalized"])
        pred_ret = float(pred_returns[i])
        if abs(pred_ret) < float(args.min_pred_return):
            skipped["low_pred_return"] += 1
            hourly_returns.append(0.0)
            continue
        stop_dist = args.stop_multiplier * atr_norm * entry

        if label == "UP":
            target = entry * (1.0 + pred_ret)
            stop = entry - stop_dist
            if target <= entry:
                skipped["contradictory_target"] += 1
                hourly_returns.append(0.0)
                continue
            exit_price, exit_reason = _resolve_exit(
                side="UP",
                target=target,
                stop=stop,
                next_high=float(row["next_high"]),
                next_low=float(row["next_low"]),
                next_close=float(row["next_close"]),
                intrabar_policy=args.intrabar_policy,
            )
            gross_ret = (exit_price - entry) / entry
        else:
            target = entry * (1.0 + pred_ret)
            stop = entry + stop_dist
            if target >= entry:
                skipped["contradictory_target"] += 1
                hourly_returns.append(0.0)
                continue
            exit_price, exit_reason = _resolve_exit(
                side="DOWN",
                target=target,
                stop=stop,
                next_high=float(row["next_high"]),
                next_low=float(row["next_low"]),
                next_close=float(row["next_close"]),
                intrabar_policy=args.intrabar_policy,
            )
            gross_ret = (entry - exit_price) / entry

        net_ret = float(gross_ret - round_trip_cost)
        hourly_returns.append(net_ret)
        trades.append(
            {
                "timestamp": int(row["timestamp"]),
                "side": label,
                "confidence": confidence,
                "confidence_bucket": _confidence_bucket(confidence),
                "entry": entry,
                "target": float(target),
                "stop": float(stop),
                "exit": float(exit_price),
                "exit_reason": exit_reason,
                "predicted_return": pred_ret,
                "gross_return": float(gross_ret),
                "net_return": net_ret,
                "entry_mode": args.entry_mode,
            }
        )

    trades_df = pd.DataFrame(trades)
    total_rows = len(frame)
    trade_count = len(trades_df)

    equity = [1.0]
    for r in hourly_returns:
        equity.append(equity[-1] * (1.0 + r))
    equity_series = pd.Series(equity)
    running_max = equity_series.cummax()
    drawdown = (equity_series - running_max) / running_max

    if trade_count > 0:
        wins = trades_df[trades_df["net_return"] > 0]
        losses = trades_df[trades_df["net_return"] <= 0]
        avg_win = float(wins["net_return"].mean()) if not wins.empty else 0.0
        avg_loss = float(losses["net_return"].mean()) if not losses.empty else 0.0
        win_rate = float((trades_df["net_return"] > 0).mean())
        mean_trade = float(trades_df["net_return"].mean())
        std_trade = float(trades_df["net_return"].std(ddof=0))
        sharpe_like_trade = float((mean_trade / std_trade) * np.sqrt(trade_count)) if std_trade > 0 else None
    else:
        avg_win = avg_loss = win_rate = mean_trade = 0.0
        sharpe_like_trade = None

    hourly_returns_arr = np.asarray(hourly_returns, dtype=float)
    mean_hourly = float(hourly_returns_arr.mean()) if len(hourly_returns_arr) else 0.0
    std_hourly = float(hourly_returns_arr.std(ddof=0)) if len(hourly_returns_arr) else 0.0
    sharpe_like_hourly = float((mean_hourly / std_hourly) * np.sqrt(24 * 365)) if std_hourly > 0 else None

    bucket_stats = []
    if trade_count > 0:
        grouped = trades_df.groupby("confidence_bucket", sort=True)
        for bucket, group in grouped:
            bucket_stats.append(
                {
                    "bucket": bucket,
                    "trades": int(len(group)),
                    "win_rate": float((group["net_return"] > 0).mean()),
                    "avg_net_return": float(group["net_return"].mean()),
                    "total_net_return": float(group["net_return"].sum()),
                }
            )

    report = {
        "config": {
            "model_dir": str(model_dir),
            "holdout_days": args.holdout_days,
            "use_calibration": bool(args.use_calibration),
            "calibration_days": args.calibration_days,
            "calibration_method": args.calibration_method,
            "confidence_threshold": args.confidence_threshold,
            "min_pred_return": args.min_pred_return,
            "stop_multiplier": args.stop_multiplier,
            "fee_rate_per_side": args.fee_rate,
            "slippage_rate_per_side": args.slippage_rate,
            "round_trip_cost": round_trip_cost,
            "entry_mode": args.entry_mode,
            "intrabar_policy": args.intrabar_policy,
            "active_features": active_features,
        },
        "counts": {
            "holdout_rows": total_rows,
            "trades_taken": trade_count,
            "skipped": skipped,
        },
        "performance": {
            "total_pnl_compounded": float(equity_series.iloc[-1] - 1.0),
            "win_rate": win_rate,
            "avg_win": avg_win,
            "avg_loss": avg_loss,
            "avg_trade_return": mean_trade,
            "max_drawdown": float(drawdown.min()),
            "sharpe_like_trade": sharpe_like_trade,
            "sharpe_like_hourly": sharpe_like_hourly,
        },
        "confidence_bucket_performance": bucket_stats,
    }

    if args.include_trades:
        report["trades"] = trades

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2), encoding="utf8")

    print(f"Saved backtest report to {args.output}")
    print(f"Holdout rows: {total_rows}")
    print(f"Trades taken: {trade_count}")
    print(f"Total compounded PnL: {report['performance']['total_pnl_compounded']:.6f}")
    print(f"Win rate: {win_rate:.6f}")
    print(f"Max drawdown: {report['performance']['max_drawdown']:.6f}")


if __name__ == "__main__":
    main()
