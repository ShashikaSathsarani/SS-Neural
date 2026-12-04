"""Signals must use closed candles only (no repainting), and the latest
signal's status (OPEN / TARGET / STOP / TIMEOUT) must follow the backtest rules.
"""
from __future__ import annotations

import time

from app.services.strategy import (
    DEFAULT_PARAMS,
    analyze,
    closed_klines,
    signal_status,
)

try:  # works whether or not tests/ is a package
    from .test_strategy import _make_klines
except ImportError:
    from test_strategy import _make_klines

HOUR = 3600.0


def _with_close_times(klines: list[dict], forming_last: bool) -> list[dict]:
    """Give fixtures Binance-style closeTime; optionally make the last candle
    still forming (closes in the future)."""
    now = float(int(time.time()))  # Binance candle times are whole seconds
    n = len(klines)
    out = []
    for i, k in enumerate(klines):
        # shift times so the last candle opened 10 minutes ago (forming) or
        # closed 10 minutes ago (finished)
        last_open = now - 600 if forming_last else now - HOUR - 600
        open_t = last_open - (n - 1 - i) * HOUR
        out.append({**k, "time": open_t, "closeTime": open_t + HOUR - 0.001})
    return out


def _klines_ending_on_first_signal() -> list[dict]:
    base = _make_klines()
    sigs = analyze(base, "TEST")
    assert sigs, "fixture must produce a signal"
    idx = next(i for i, k in enumerate(base) if k["time"] == sigs[0]["time"])
    return base[: idx + 1]  # the signal candle is the LAST candle


def test_closed_klines_drops_only_a_forming_last_candle():
    forming = _with_close_times(_make_klines(), forming_last=True)
    finished = _with_close_times(_make_klines(), forming_last=False)
    assert len(closed_klines(forming)) == len(forming) - 1
    assert len(closed_klines(finished)) == len(finished)
    assert closed_klines([]) == []


def test_fixtures_without_close_time_are_treated_as_closed():
    k = _make_klines()
    assert len(closed_klines(k)) == len(k)


def test_cross_on_forming_candle_is_not_a_signal():
    kl = _with_close_times(_klines_ending_on_first_signal(), forming_last=True)
    last_time = kl[-1]["time"]
    # Old behaviour: the forming candle produces a signal ...
    assert any(s["time"] == last_time for s in analyze(kl, "TEST"))
    # ... new behaviour: it doesn't, because that candle hasn't closed yet.
    assert not any(s["time"] == last_time for s in analyze(closed_klines(kl), "TEST"))


def test_same_cross_counts_once_the_candle_has_closed():
    kl = _with_close_times(_klines_ending_on_first_signal(), forming_last=False)
    sigs = analyze(closed_klines(kl), "TEST")
    assert sigs and sigs[-1]["time"] == kl[-1]["time"]
    # entry time is the candle's close, rounded up from x:59:59.999
    assert sigs[-1]["closeTime"] == kl[-1]["time"] + HOUR


def _flat(n: int = 80, price: float = 100.0) -> list[dict]:
    return [
        {"time": float(i) * HOUR, "open": price, "high": price + 1, "low": price - 1,
         "close": price, "volume": 1.0}
        for i in range(n)
    ]


def _sig(t: float, direction: str = "BUY") -> dict:
    if direction == "BUY":
        return {"time": t, "direction": "BUY", "entry": 100.0, "stop": 90.0, "target": 120.0}
    return {"time": t, "direction": "SELL", "entry": 100.0, "stop": 110.0, "target": 80.0}


def test_status_open_counts_bars_and_reports_last_price():
    k = _flat(20)
    st = signal_status(k, _sig(k[10]["time"]))
    assert st["status"] == "OPEN" and st["barsElapsed"] == 9 and st["lastPrice"] == 100.0


def test_status_target_and_stop_and_both_hit_is_stop():
    k = _flat(30)
    k[12]["high"] = 121.0
    assert signal_status(k, _sig(k[10]["time"]))["status"] == "TARGET"
    k = _flat(30)
    k[12]["low"] = 89.0
    st = signal_status(k, _sig(k[10]["time"]))
    assert st["status"] == "STOP" and st["exitPrice"] == 90.0 and st["barsElapsed"] == 2
    k = _flat(30)
    k[12]["low"], k[12]["high"] = 89.0, 121.0
    assert signal_status(k, _sig(k[10]["time"]))["status"] == "STOP"  # worst case


def test_status_sell_direction():
    k = _flat(30)
    k[15]["low"] = 79.0
    assert signal_status(k, _sig(k[10]["time"], "SELL"))["status"] == "TARGET"


def test_status_timeout_after_max_bars():
    k = _flat(80)
    st = signal_status(k, _sig(k[5]["time"]), max_bars=60)
    assert st["status"] == "TIMEOUT" and st["barsElapsed"] == 60 and st["exitTime"] == k[65]["time"]


def test_default_params_unchanged():
    assert DEFAULT_PARAMS.ema_fast == 12 and DEFAULT_PARAMS.ema_slow == 26
