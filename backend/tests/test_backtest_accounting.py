"""Backtest accounting: open vs expired trades, closed-trade statistics and
exit-ordered equity (Strategy Analytics page)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.services.strategy import backtest, equity_from_trades, summarize  # noqa: E402

OPTS = {"maxBars": 60, "startEquity": 10000, "riskPerTrade": 0.02}


def _klines(n, price=100.0):
    return [
        {"time": float(i * 3600), "open": price, "high": price, "low": price,
         "close": price, "volume": 1.0}
        for i in range(n)
    ]


def _sig(time, symbol="TEST", direction="BUY", confidence=70.0):
    return {"time": time, "symbol": symbol, "direction": direction, "entry": 100.0,
            "stop": 90.0, "target": 120.0, "confidence": confidence, "atr": 5.0,
            "rsi": 55.0, "emaFast": 101.0, "emaSlow": 99.0}


def test_recent_signal_is_open_not_expired():
    k = _klines(30)  # only 19 candles after the signal, fewer than 60
    k[-1]["close"] = 105.0
    r = backtest(k, [_sig(k[10]["time"])], OPTS)
    t = r["trades"][0]
    assert t["status"] == "OPEN" and t["outcome"] == "open"
    assert t["rMultiple"] == 0.5  # marked to the latest close
    assert r["equity"] == [{"time": k[10]["time"], "equity": 10000.0}]  # not booked
    s = summarize(r)
    assert s["open"] == 1 and s["closed"] == 0 and s["outcomeCounts"]["OPEN"] == 1
    assert s["expectancyR"] == 0.0 and s["bestTradeR"] == 0.0


def test_expired_trade_counts_in_stats_and_equity():
    k = _klines(80)
    k[70]["close"] = 105.0  # expires 0.5R in profit
    r = backtest(k, [_sig(k[10]["time"])], OPTS)
    t = r["trades"][0]
    assert t["status"] == "TIMEOUT" and t["rMultiple"] == 0.5
    assert r["equity"][-1]["equity"] == 10000.0 * (1 + 0.02 * 0.5)
    s = summarize(r)
    assert s["closed"] == 1 and s["timeouts"] == 1
    assert s["winRate"] == 100.0  # closed with R > 0
    assert s["winRateAll"] == 0.0  # TP hit rate
    assert s["expectancyR"] == 0.5
    assert s["avgWinR"] == 0.5 and s["profitFactor"] == float("inf")
    assert s["perSymbol"][0]["expired"] == 1 and s["perSymbol"][0]["winRate"] == 100.0


def test_stats_mix_and_open_excluded():
    k = _klines(120)
    k[12]["high"] = 125.0  # signal at 10 -> TP at 12  (+2R)
    k[22]["low"] = 85.0    # signal at 20 -> SL at 22  (-1R)
    k[100]["close"] = 95.0  # signal at 40 -> expires at 100 (-0.5R)
    sigs = [_sig(k[10]["time"]), _sig(k[20]["time"]), _sig(k[40]["time"]),
            _sig(k[110]["time"])]  # last one is still open
    s = summarize(backtest(k, sigs, OPTS))
    assert (s["wins"], s["losses"], s["timeouts"], s["open"]) == (1, 1, 1, 1)
    assert s["closed"] == 3
    assert round(s["winRate"], 6) == round(100 / 3, 6)
    assert round(s["expectancyR"], 6) == round((2 - 1 - 0.5) / 3, 6)
    assert s["avgLossR"] == -0.75 and s["worstTradeR"] == -1.0
    assert round(s["profitFactor"], 6) == round(2 / 1.5, 6)
    assert sum(b["count"] for b in s["rBuckets"]) == 3  # open trade not bucketed


def test_equity_steps_in_exit_order_across_symbols():
    # B closes before A although A was opened first.
    a = {"signal": _sig(0.0, "A"), "status": "TARGET", "exitTime": 500.0, "rMultiple": 2.0}
    b = {"signal": _sig(100.0, "B"), "status": "STOP", "exitTime": 200.0, "rMultiple": -1.0}
    o = {"signal": _sig(300.0, "C"), "status": "OPEN", "exitTime": 900.0, "rMultiple": 1.0}
    eq = equity_from_trades([a, b, o])
    assert [p["time"] for p in eq["equity"]] == [0.0, 200.0, 500.0]
    assert eq["equity"][1]["equity"] == 10000.0 * 0.98
    assert eq["equity"][2]["equity"] == 10000.0 * 0.98 * 1.04
    assert eq["closedTrades"] == 2
    assert round(eq["maxDrawdownPct"], 6) == 2.0
