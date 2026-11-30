"""Basic shape tests for the ported indicators."""
from __future__ import annotations

import math

from app.services.indicators import atr, ema, macd, rsi, sma, slope


def test_sma_warmup_and_values():
    vals = [1, 2, 3, 4, 5]
    out = sma(vals, 3)
    for v in out[:2]:
        assert math.isnan(v)
    assert out[2] == 2.0  # mean(1,2,3)
    assert out[3] == 3.0  # mean(2,3,4)
    assert out[4] == 4.0  # mean(3,4,5)


def test_ema_seeds_with_sma_of_first_period():
    vals = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]
    out = ema(vals, 5)
    for v in out[:4]:
        assert math.isnan(v)
    assert out[4] == 3.0  # SMA of first 5 values
    k = 2.0 / 6.0
    assert out[5] == 6 * k + 3.0 * (1 - k)


def test_rsi_in_range_with_nan_warmup():
    vals = [50, 51, 49, 52, 48, 53, 47, 54, 46, 55, 45, 56, 44, 57, 43, 58, 42]
    out = rsi(vals, 14)
    for v in out[:14]:
        assert math.isnan(v)
    for v in out[14:]:
        assert 0.0 <= v <= 100.0


def test_atr_positive_after_warmup():
    highs = [10, 12, 11, 13, 12, 14, 13, 15, 14, 16, 15, 17, 16, 18, 17, 19]
    lows = [8, 10, 9, 11, 10, 12, 11, 13, 12, 14, 13, 15, 14, 16, 15, 17]
    closes = [9, 11, 10, 12, 11, 13, 12, 14, 13, 15, 14, 16, 15, 17, 16, 18]
    out = atr(highs, lows, closes, 14)
    for v in out[:14]:
        assert math.isnan(v)
    for v in out[14:]:
        assert v > 0.0


def test_macd_hist_shape():
    vals = list(range(1, 60))
    macd_line, signal, hist = macd(vals, 12, 26, 9)
    assert len(macd_line) == len(vals)
    assert len(signal) == len(vals)
    assert len(hist) == len(vals)
    assert math.isnan(hist[0])
    # Once the signal EMA is seeded the histogram is finite at the tail.
    assert not math.isnan(hist[-1])


def test_slope_warmup_and_diff():
    vals = [1, 2, 3, 4, 5, 6]
    out = slope(vals, 3)
    for v in out[:3]:
        assert math.isnan(v)
    assert out[3] == 3.0  # vals[3] - vals[0]
    assert out[5] == 3.0  # constant diff
