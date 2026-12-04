"""Smoke tests for the strategy engine port."""
from __future__ import annotations

from app.services.strategy import (
    DEFAULT_PARAMS,
    analyze,
    backtest,
    summarize,
)


def _make_klines(n: int = 120) -> list[dict]:
    """Synthetic series: down-oscillation (bars 0..39) then up-oscillation.

    The first phase keeps EMA(fast) below EMA(slow) after warmup with RSI in
    the lower band; the second phase flips it, producing a clean EMA up-cross
    with RSI in [50, 70] and MACD histogram > 0 — i.e. a BUY signal.
    """
    closes: list[float] = []
    c = 100.0
    for i in range(n):
        if i < 40:
            diff = -2.0 if i % 2 == 0 else 1.0  # net downtrend, RSI ~ low/mid
        else:
            diff = 2.0 if i % 2 == 0 else -1.0  # net uptrend, RSI ~ mid/high
        c += diff
        closes.append(c)

    klines: list[dict] = []
    for i, cl in enumerate(closes):
        klines.append(
            {
                "time": float(i * 3600),
                "open": closes[i - 1] if i > 0 else cl,
                "high": cl + 0.5,
                "low": cl - 0.5,
                "close": cl,
                "volume": 1000.0,
            }
        )
    return klines


def _flat_klines(n: int = 80, price: float = 100.0) -> list[dict]:
    return [
        {
            "time": float(i * 3600),
            "open": price,
            "high": price,
            "low": price,
            "close": price,
            "volume": 1000.0,
        }
        for i in range(n)
    ]


def _signal(time: float, direction: str = "BUY") -> dict:
    return {
        "time": time,
        "symbol": "TEST",
        "direction": direction,
        "entry": 100.0,
        "stop": 90.0,
        "target": 120.0,
        "confidence": 70.0,
        "atr": 5.0,
        "rsi": 55.0,
        "emaFast": 101.0,
        "emaSlow": 99.0,
    }


def test_default_params_match_reference():
    assert DEFAULT_PARAMS.ema_fast == 12
    assert DEFAULT_PARAMS.ema_slow == 26
    assert DEFAULT_PARAMS.rsi_period == 14
    assert DEFAULT_PARAMS.atr_period == 14
    assert DEFAULT_PARAMS.atr_stop_mult == 1.5
    assert DEFAULT_PARAMS.rr_ratio == 2
    assert DEFAULT_PARAMS.rsi_lower == 30
    assert DEFAULT_PARAMS.rsi_upper == 70
    assert DEFAULT_PARAMS.min_confidence == 55


def test_analyze_detects_buy_cross():
    klines = _make_klines()
    sigs = analyze(klines, "TEST")
    assert len(sigs) >= 1, "expected at least one signal from the up-cross"
    assert all(s["direction"] in ("BUY", "SELL") for s in sigs)
    assert sigs[0]["direction"] == "BUY"
    # Every signal carries the full contract shape.
    for s in sigs:
        assert set(s) == {
            "time", "symbol", "direction", "entry", "stop", "target",
            "confidence", "atr", "rsi", "emaFast", "emaSlow",
            "closeTime",  # entry time = signal candle's close (added 2026-12-01)
        }


def test_backtest_timeout_is_a_closed_trade():
    klines = _flat_klines(80)
    sig = _signal(klines[10]["time"])  # BUY, stop 90 / target 120
    result = backtest(klines, [sig], {"maxBars": 60, "startEquity": 10000, "riskPerTrade": 0.02})

    # No wick reaches stop/target within 60 candles -> expired at candle 70's
    # close. It is a closed trade (0R here), so the equity curve records it.
    assert result["trades"][0]["status"] == "TIMEOUT"
    assert result["trades"][0]["outcome"] == "timeout"
    assert result["trades"][0]["rMultiple"] == 0.0
    assert result["trades"][0]["exitTime"] == klines[70]["time"]
    assert result["equity"] == [
        {"time": sig["time"], "equity": 10000.0},
        {"time": klines[70]["time"], "equity": 10000.0},
    ]


def test_backtest_target_pushes_equity():
    klines = _flat_klines(80)
    klines[11]["high"] = 125.0  # wick punches through the 120 target
    sig = _signal(klines[10]["time"])
    result = backtest(klines, [sig], {"maxBars": 60, "startEquity": 10000, "riskPerTrade": 0.02})

    trade = result["trades"][0]
    assert trade["status"] == "TARGET"
    assert trade["outcome"] == "target"
    assert trade["rMultiple"] == 2.0  # (120-100) / |100-90|
    # position = (10000 * 0.02) / 10 = 20 ; pnl/unit = 20 -> tradePnL = 400
    assert result["equity"][-1]["equity"] == 10400.0
    assert len(result["equity"]) == 2  # initial + one resolved step


def test_summarize_fields_present():
    klines = _make_klines()
    sigs = analyze(klines, "TEST")
    result = backtest(klines, sigs)
    s = summarize(result)

    expected = {
        "trades", "open", "closed", "wins", "losses", "timeouts", "winRate",
        "winRateAll", "profitFactor", "expectancyR", "avgWinR", "avgLossR",
        "avgTradeR", "bestTradeR", "worstTradeR", "maxWinStreak", "maxLossStreak",
        "outcomeCounts", "rBuckets", "confidenceBands", "perSymbol",
    }
    assert expected.issubset(s.keys())
    assert set(s["outcomeCounts"]) == {"OPEN", "TARGET", "STOP", "TIMEOUT"}
    assert len(s["rBuckets"]) == 7
    assert [b["bucket"] for b in s["rBuckets"]] == [
        "≤ -1.5R", "-1.5R..-0.5R", "-0.5R..0R",
        "0R..0.5R", "0.5R..1.5R", "1.5R..3R", "> 3R",
    ]
    assert len(s["confidenceBands"]) == 5
    assert [b["band"] for b in s["confidenceBands"]] == [
        "0–40%", "40–55%", "55–70%", "70–85%", "85–100%",
    ]


def test_summarize_profit_factor_inf_becomes_null_via_sanitize():
    from app.models.schemas import sanitize

    # Two target trades, no losses -> profitFactor = Infinity -> sanitized to None.
    klines = _flat_klines(80)
    klines[11]["high"] = 125.0
    sig = _signal(klines[10]["time"])
    result = backtest(klines, [sig], {"maxBars": 60})
    s = sanitize(summarize(result))
    assert s["profitFactor"] is None
