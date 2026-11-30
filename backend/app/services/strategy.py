"""Strategy engine — low-risk trend-following setup.

Pure, deterministic functions operating on plain kline dicts so they are
trivially unit-testable and produce reproducible backtest outputs.

Rules:
  BUY  when EMA(fast) crosses ABOVE EMA(slow), RSI in [50, rsiUpper], MACD hist > 0.
  SELL when EMA(fast) crosses BELOW EMA(slow), RSI in [rsiLower, 50], MACD hist < 0.

Risk per signal (fixed 2:1 R:R via atrStopMult * rrRatio):
  Entry  = close of signal candle
  Stop   = entry -/+ atrStopMult * ATR
  Target = entry +/- atrStopMult * rrRatio * ATR

Confidence is a 0-100 blend of trend slope, RSI momentum and volume conviction,
scaled by MACD direction coherence, then filtered by ``minConfidence``.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Literal, Sequence

import numpy as np

from .indicators import atr as _atr
from .indicators import ema, macd, rsi, sma

Direction = Literal["BUY", "SELL", "FLAT"]
SignalStatus = Literal["OPEN", "TARGET", "STOP", "TIMEOUT"]

Kline = dict  # {"time","open","high","low","close","volume"}


@dataclass
class StrategyParams:
    """Strategy configuration (mirrors ``StrategyParams`` in strategy.ts)."""

    ema_fast: int = 12
    ema_slow: int = 26
    rsi_period: int = 14
    atr_period: int = 14
    atr_stop_mult: float = 1.5
    rr_ratio: float = 2.0
    rsi_lower: float = 30.0
    rsi_upper: float = 70.0
    min_confidence: float = 55.0


DEFAULT_PARAMS = StrategyParams()


@dataclass
class FeatureSet:
    closes: np.ndarray
    highs: np.ndarray
    lows: np.ndarray
    volumes: np.ndarray
    ema_fast: np.ndarray
    ema_slow: np.ndarray
    rsi: np.ndarray
    atr: np.ndarray
    macd_hist: np.ndarray
    vol_sma: np.ndarray


def build_features(klines: Sequence[Kline], p: StrategyParams) -> FeatureSet:
    """Compute every indicator array used by the engine (mirrors ``buildFeatures``)."""
    closes = np.array([float(k["close"]) for k in klines], dtype=float)
    highs = np.array([float(k["high"]) for k in klines], dtype=float)
    lows = np.array([float(k["low"]) for k in klines], dtype=float)
    volumes = np.array([float(k["volume"]) for k in klines], dtype=float)
    ema_fast = ema(closes, p.ema_fast)
    ema_slow = ema(closes, p.ema_slow)
    rsi_arr = rsi(closes, p.rsi_period)
    atr_arr = _atr(highs, lows, closes, p.atr_period)
    _, _, macd_hist = macd(closes, p.ema_fast, p.ema_slow, 9)
    vol_sma = sma(volumes, 20)
    return FeatureSet(
        closes, highs, lows, volumes, ema_fast, ema_slow, rsi_arr, atr_arr, macd_hist, vol_sma
    )


def _sma_manual(values: Sequence[float], period: int) -> np.ndarray:
    """Volume SMA used for conviction scoring (identical to ``sma``)."""
    return sma(values, period)


def _compute_confidence(f: FeatureSet, i: int, direction: Direction) -> int:
    """0-100 confidence score (mirrors ``computeConfidence`` in strategy.ts)."""
    if direction == "FLAT":
        return 0

    # 1. Trend strength: normalized EMA separation slope over 3 bars.
    sep_now = f.ema_fast[i] - f.ema_slow[i]
    sep_prev = f.ema_fast[i - 3] - f.ema_slow[i - 3]
    sep_delta = 0.0 if math.isnan(sep_prev) else sep_now - sep_prev
    trend_score = min(1.0, abs(sep_delta) / (f.closes[i] * 0.0015))

    # 2. Momentum: distance of RSI from the neutral 50 line.
    rsi_dist = abs(f.rsi[i] - 50.0)
    momentum_score = min(1.0, rsi_dist / 20.0)

    # 3. Volume conviction vs. its 20-period average.
    vol = f.volumes[i]
    vol_avg = f.vol_sma[i]
    vol_ratio = 1.0 if (math.isnan(vol_avg) or vol_avg == 0) else vol / vol_avg
    volume_score = min(1.0, max(0.0, (vol_ratio - 1.0) / 1.5 + 0.3))

    # Direction coherence: a BUY against falling MACD is penalized.
    if (direction == "BUY" and f.macd_hist[i] > 0) or (direction == "SELL" and f.macd_hist[i] < 0):
        dir_coherence = 1.0
    else:
        dir_coherence = 0.3

    raw = 0.4 * trend_score + 0.35 * momentum_score + 0.25 * volume_score
    # JS Math.round on a non-negative value == floor(x + 0.5).
    score = math.floor(raw * dir_coherence * 100 + 0.5)
    return max(0, min(100, score))


def analyze(
    klines: Sequence[Kline],
    symbol: str,
    params: StrategyParams = DEFAULT_PARAMS,
) -> list[dict]:
    """Run the strategy across the kline series, returning every passing signal.

    Mirrors ``analyze`` in strategy.ts. The returned list is chronological; the
    last element is the most recent ("live") signal.
    """
    if len(klines) < max(params.ema_slow, params.atr_period) + 5:
        return []
    f = build_features(klines, params)
    signals: list[dict] = []

    for i in range(params.ema_slow + 1, len(klines)):
        if (
            math.isnan(f.ema_fast[i])
            or math.isnan(f.ema_slow[i])
            or math.isnan(f.ema_fast[i - 1])
            or math.isnan(f.ema_slow[i - 1])
            or math.isnan(f.rsi[i])
            or math.isnan(f.atr[i])
            or math.isnan(f.macd_hist[i])
        ):
            continue

        cross_up = f.ema_fast[i - 1] <= f.ema_slow[i - 1] and f.ema_fast[i] > f.ema_slow[i]
        cross_down = f.ema_fast[i - 1] >= f.ema_slow[i - 1] and f.ema_fast[i] < f.ema_slow[i]

        direction: Direction = "FLAT"
        if cross_up and 50.0 <= f.rsi[i] <= params.rsi_upper and f.macd_hist[i] > 0:
            direction = "BUY"
        elif cross_down and params.rsi_lower <= f.rsi[i] <= 50.0 and f.macd_hist[i] < 0:
            direction = "SELL"

        if direction == "FLAT":
            continue

        entry = f.closes[i]
        atr_val = f.atr[i]
        stop_dist = atr_val * params.atr_stop_mult
        target_dist = stop_dist * params.rr_ratio

        if direction == "BUY":
            stop = entry - stop_dist
            target = entry + target_dist
        else:
            stop = entry + stop_dist
            target = entry - target_dist

        confidence = _compute_confidence(f, i, direction)
        if confidence < params.min_confidence:
            continue

        signals.append(
            {
                "time": float(klines[i]["time"]),
                "symbol": symbol,
                "direction": direction,
                "entry": float(entry),
                "stop": float(stop),
                "target": float(target),
                "confidence": float(confidence),
                "atr": float(atr_val),
                "rsi": float(f.rsi[i]),
                "emaFast": float(f.ema_fast[i]),
                "emaSlow": float(f.ema_slow[i]),
            }
        )

    return signals


def backtest(
    klines: Sequence[Kline],
    signals: Sequence[dict],
    opts: dict[str, Any] | None = None,
) -> dict:
    """Backtest signals against their klines by walking forward on wick extremes.

    Mirrors ``backtest`` in strategy.ts exactly:
      - maxBars=60, startEquity=10000, riskPerTrade=0.02
      - stop/target hit via candle wicks; ambiguous bar => stop first
      - timeout = exit at close after maxBars; not-resolved trades are recorded
        with status "TIMEOUT" and are NOT pushed to the equity curve (equity only
        steps on resolved TARGET/STOP)
      - position size = (equity * riskPerTrade) / riskPerUnit
    """
    opts = opts or {}
    max_bars = opts.get("maxBars", 60)
    start_equity = opts.get("startEquity", 10000)
    risk_per_trade = opts.get("riskPerTrade", 0.02)

    trades: list[dict] = []
    first_time = signals[0]["time"] if signals else klines[0]["time"]
    equity_curve: list[dict] = [{"time": float(first_time), "equity": float(start_equity)}]

    equity = float(start_equity)
    peak = equity
    max_dd = 0.0
    returns: list[float] = []

    time_idx: dict[float, int] = {}
    for idx, k in enumerate(klines):
        time_idx[k["time"]] = idx

    for sig in signals:
        start_idx = time_idx.get(sig["time"])
        if start_idx is None:
            continue

        end_idx = min(len(klines) - 1, start_idx + max_bars)
        outcome = "timeout"
        status: SignalStatus = "TIMEOUT"
        exit_price = klines[end_idx]["close"]
        exit_time = klines[end_idx]["time"]
        resolved = False

        for j in range(start_idx + 1, end_idx + 1):
            k = klines[j]
            long_ = sig["direction"] == "BUY"
            stop_hit = (k["low"] <= sig["stop"]) if long_ else (k["high"] >= sig["stop"])
            target_hit = (k["high"] >= sig["target"]) if long_ else (k["low"] <= sig["target"])

            if stop_hit and target_hit:
                outcome, status = "stop", "STOP"
                exit_price, exit_time = sig["stop"], k["time"]
                resolved = True
                break
            if target_hit:
                outcome, status = "target", "TARGET"
                exit_price, exit_time = sig["target"], k["time"]
                resolved = True
                break
            if stop_hit:
                outcome, status = "stop", "STOP"
                exit_price, exit_time = sig["stop"], k["time"]
                resolved = True
                break
            exit_price, exit_time = k["close"], k["time"]

        risk_per_unit = abs(sig["entry"] - sig["stop"])
        pnl = (exit_price - sig["entry"]) if sig["direction"] == "BUY" else (sig["entry"] - exit_price)
        r_multiple = 0.0 if risk_per_unit == 0 else pnl / risk_per_unit
        pnl_pct = 0.0 if sig["entry"] == 0 else (pnl / sig["entry"]) * 100.0

        if resolved:
            position = 0.0 if risk_per_unit == 0 else (equity * risk_per_trade) / risk_per_unit
            trade_pnl = position * pnl
            equity += trade_pnl
            returns.append(0.0 if risk_per_unit == 0 else pnl / risk_per_unit)
            peak = max(peak, equity)
            if peak > 0:
                max_dd = max(max_dd, (peak - equity) / peak)
            equity_curve.append({"time": float(exit_time), "equity": float(equity)})

        trades.append(
            {
                "signal": sig,
                "status": status,
                "exitTime": float(exit_time),
                "exitPrice": float(exit_price),
                "outcome": outcome,
                "pnlPct": float(pnl_pct),
                "rMultiple": float(r_multiple),
            }
        )

    wins = sum(1 for t in trades if t["outcome"] == "target")
    losses = sum(1 for t in trades if t["outcome"] == "stop")
    decided = wins + losses
    win_rate = 0.0 if decided == 0 else (wins / decided) * 100.0
    total_return_pct = 0.0 if start_equity == 0 else ((equity - start_equity) / start_equity) * 100.0

    n_ret = len(returns) or 1
    mean = sum(returns) / n_ret
    variance = sum((r - mean) ** 2 for r in returns) / n_ret
    std = math.sqrt(variance) or 1e-9
    sharpe = (mean / std) * math.sqrt(len(returns) or 1)

    return {
        "trades": trades,
        "wins": wins,
        "losses": losses,
        "winRate": win_rate,
        "totalReturnPct": total_return_pct,
        "sharpe": sharpe,
        "maxDrawdownPct": max_dd * 100.0,
        "equity": equity_curve,
    }


def snapshot(klines: Sequence[Kline], params: StrategyParams = DEFAULT_PARAMS) -> dict | None:
    """Current indicator snapshot for the last candle (mirrors ``snapshot``).

    Returns ``None`` when there is not enough warmup data.
    """
    if len(klines) < max(params.ema_slow, params.atr_period) + 5:
        return None
    f = build_features(klines, params)
    i = len(klines) - 1
    fast = f.ema_fast[i]
    slow = f.ema_slow[i]
    if math.isnan(fast) or math.isnan(slow):
        trend = "FLAT"
    else:
        trend = "UP" if fast > slow else "DOWN"
    return {
        "emaFast": float(fast),
        "emaSlow": float(slow),
        "trend": trend,
        "rsi": float(f.rsi[i]),
        "atr": float(f.atr[i]),
        "macdHist": float(f.macd_hist[i]),
        "price": float(f.closes[i]),
    }


def _r_bucket(r: float) -> str:
    if r <= -1.5:
        return "≤ -1.5R"
    if r <= -0.5:
        return "-1.5R..-0.5R"
    if r < 0:
        return "-0.5R..0R"
    if r < 0.5:
        return "0R..0.5R"
    if r < 1.5:
        return "0.5R..1.5R"
    if r < 3:
        return "1.5R..3R"
    return "> 3R"


CONFIDENCE_BANDS: list[tuple[str, int, int]] = [
    ("0–40%", 0, 40),
    ("40–55%", 40, 55),
    ("55–70%", 55, 70),
    ("70–85%", 70, 85),
    ("85–100%", 85, 101),
]

_R_BUCKET_ORDER = [
    "≤ -1.5R",
    "-1.5R..-0.5R",
    "-0.5R..0R",
    "0R..0.5R",
    "0.5R..1.5R",
    "1.5R..3R",
    "> 3R",
]


def summarize(result: dict | Any) -> dict:
    """Extended statistics on top of a BacktestResult (mirrors ``summarize``).

    Accepts either a dict (with a ``trades`` key) or any object exposing
    ``.trades``. Trade records are the dicts produced by :func:`backtest`.
    """
    trades = result["trades"] if isinstance(result, dict) else result.trades

    open_ = sum(1 for t in trades if t["status"] == "OPEN")
    closed = [t for t in trades if t["status"] != "OPEN"]
    wins = sum(1 for t in trades if t["status"] == "TARGET")
    losses = sum(1 for t in trades if t["status"] == "STOP")
    timeouts = sum(1 for t in trades if t["status"] == "TIMEOUT")
    decided = wins + losses
    win_rate = 0.0 if decided == 0 else (wins / decided) * 100.0
    win_rate_all = 0.0 if len(closed) == 0 else (wins / len(closed)) * 100.0

    gross_win = sum(t["rMultiple"] for t in trades if t["rMultiple"] > 0)
    gross_loss = abs(sum(t["rMultiple"] for t in trades if t["rMultiple"] < 0))
    if gross_loss == 0:
        profit_factor = float("inf") if gross_win > 0 else 0.0
    else:
        profit_factor = gross_win / gross_loss

    decided_rs = [t["rMultiple"] for t in trades if t["status"] == "TARGET"] + [
        t["rMultiple"] for t in trades if t["status"] == "STOP"
    ]
    expectancy_r = 0.0 if len(decided_rs) == 0 else sum(decided_rs) / len(decided_rs)
    avg_win_r = (
        0.0
        if wins == 0
        else sum(t["rMultiple"] for t in trades if t["status"] == "TARGET") / wins
    )
    avg_loss_r = (
        0.0
        if losses == 0
        else sum(t["rMultiple"] for t in trades if t["status"] == "STOP") / losses
    )
    avg_trade_r = 0.0 if len(closed) == 0 else sum(t["rMultiple"] for t in closed) / len(closed)

    all_r = [t["rMultiple"] for t in trades]
    best_trade_r = max(all_r) if all_r else 0.0
    worst_trade_r = min(all_r) if all_r else 0.0

    max_win_streak = 0
    max_loss_streak = 0
    cur_win = 0
    cur_loss = 0
    for t in trades:
        if t["status"] == "TARGET":
            cur_win += 1
            cur_loss = 0
            max_win_streak = max(max_win_streak, cur_win)
        elif t["status"] == "STOP":
            cur_loss += 1
            cur_win = 0
            max_loss_streak = max(max_loss_streak, cur_loss)
        else:
            cur_win = 0
            cur_loss = 0

    outcome_counts = {"OPEN": open_, "TARGET": wins, "STOP": losses, "TIMEOUT": timeouts}

    r_map: dict[str, int] = {}
    for t in trades:
        key = _r_bucket(t["rMultiple"])
        r_map[key] = r_map.get(key, 0) + 1
    r_buckets = [{"bucket": b, "count": r_map.get(b, 0)} for b in _R_BUCKET_ORDER]

    confidence_bands = []
    for band, bmin, bmax in CONFIDENCE_BANDS:
        in_band = [
            t
            for t in trades
            if bmin <= t["signal"]["confidence"] < bmax
            and t["status"] != "OPEN"
            and t["status"] != "TIMEOUT"
        ]
        w = sum(1 for t in in_band if t["status"] == "TARGET")
        d = len(in_band)
        confidence_bands.append(
            {
                "band": band,
                "trades": d,
                "winRate": 0.0 if d == 0 else (w / d) * 100.0,
                "avgR": 0.0 if d == 0 else sum(t["rMultiple"] for t in in_band) / d,
            }
        )

    # Per-symbol breakdown preserving first-occurrence order (matches TS Set).
    symbols: list[str] = []
    for t in trades:
        if t["signal"]["symbol"] not in symbols:
            symbols.append(t["signal"]["symbol"])
    per_symbol = []
    for symbol in symbols:
        sub = [t for t in trades if t["signal"]["symbol"] == symbol]
        sw = sum(1 for t in sub if t["status"] == "TARGET")
        sl = sum(1 for t in sub if t["status"] == "STOP")
        d = sw + sl
        total_r = sum(t["rMultiple"] for t in sub)
        per_symbol.append(
            {
                "symbol": symbol,
                "trades": len(sub),
                "winRate": 0.0 if d == 0 else (sw / d) * 100.0,
                "totalR": total_r,
                "avgR": 0.0 if len(sub) == 0 else total_r / len(sub),
            }
        )

    return {
        "trades": len(trades),
        "open": open_,
        "closed": len(closed),
        "wins": wins,
        "losses": losses,
        "timeouts": timeouts,
        "winRate": win_rate,
        "winRateAll": win_rate_all,
        "profitFactor": profit_factor,
        "expectancyR": expectancy_r,
        "avgWinR": avg_win_r,
        "avgLossR": avg_loss_r,
        "avgTradeR": avg_trade_r,
        "bestTradeR": best_trade_r,
        "worstTradeR": worst_trade_r,
        "maxWinStreak": max_win_streak,
        "maxLossStreak": max_loss_streak,
        "outcomeCounts": outcome_counts,
        "rBuckets": r_buckets,
        "confidenceBands": confidence_bands,
        "perSymbol": per_symbol,
    }


def params_from_query(
    emaFast: int | None = None,
    emaSlow: int | None = None,
    rsiPeriod: int | None = None,
    atrPeriod: int | None = None,
    atrStopMult: float | None = None,
    rrRatio: float | None = None,
    rsiLower: float | None = None,
    rsiUpper: float | None = None,
    minConfidence: float | None = None,
) -> StrategyParams:
    """Build :class:`StrategyParams` from optional camelCase query overrides.

    Any ``None`` argument falls back to the matching ``DEFAULT_PARAMS`` value,
    so route handlers can forward only the overrides the frontend supplied
    without disturbing the rest of the strategy configuration.
    """
    base = dict(DEFAULT_PARAMS.__dict__)
    overrides = {
        "ema_fast": emaFast,
        "ema_slow": emaSlow,
        "rsi_period": rsiPeriod,
        "atr_period": atrPeriod,
        "atr_stop_mult": atrStopMult,
        "rr_ratio": rrRatio,
        "rsi_lower": rsiLower,
        "rsi_upper": rsiUpper,
        "min_confidence": minConfidence,
    }
    for key, value in overrides.items():
        if value is not None:
            base[key] = value
    return StrategyParams(**base)
