"""Technical indicators — pure functions over numpy arrays.

Every function returns a float numpy array aligned with the input length and
uses ``NaN`` for warmup positions so downstream NaN-skipping logic behaves
consistently across the API boundary.
"""
from __future__ import annotations

import math
from typing import Sequence

import numpy as np


def sma(values: Sequence[float], period: int) -> np.ndarray:
    """Simple moving average with NaN warmup (matches ``indicators.ts::sma``)."""
    n = len(values)
    out = np.full(n, np.nan, dtype=float)
    if period <= 0:
        return out
    s = 0.0
    for i in range(n):
        s += float(values[i])
        if i >= period:
            s -= float(values[i - period])
        if i >= period - 1:
            out[i] = s / period
    return out


def ema(values: Sequence[float], period: int) -> np.ndarray:
    """Exponential moving average seeded with the SMA of the first ``period`` samples.

    Lengths shorter than ``period`` are NaN. Matches ``indicators.ts::ema``.
    """
    n = len(values)
    out = np.full(n, np.nan, dtype=float)
    if n < period or period <= 0:
        return out
    k = 2.0 / (period + 1)
    s = 0.0
    for i in range(period):
        s += float(values[i])
    prev = s / period
    out[period - 1] = prev
    for i in range(period, n):
        prev = float(values[i]) * k + prev * (1.0 - k)
        out[i] = prev
    return out


def rsi(values: Sequence[float], period: int = 14) -> np.ndarray:
    """Wilder's RSI. NaN for the first ``period`` samples.

    Matches ``indicators.ts::rsi`` exactly, including the seed using ``>=`` for
    gains and the per-step using strict ``>0`` / ``<0`` for up/down moves.
    """
    n = len(values)
    out = np.full(n, np.nan, dtype=float)
    if n <= period or period <= 0:
        return out

    gain = 0.0
    loss = 0.0
    for i in range(1, period + 1):
        diff = float(values[i]) - float(values[i - 1])
        if diff >= 0:
            gain += diff
        else:
            loss -= diff
    avg_gain = gain / period
    avg_loss = loss / period
    out[period] = 100.0 if avg_loss == 0 else 100.0 - 100.0 / (1.0 + avg_gain / avg_loss)

    for i in range(period + 1, n):
        diff = float(values[i]) - float(values[i - 1])
        up = diff if diff > 0 else 0.0
        dn = -diff if diff < 0 else 0.0
        avg_gain = (avg_gain * (period - 1) + up) / period
        avg_loss = (avg_loss * (period - 1) + dn) / period
        out[i] = 100.0 if avg_loss == 0 else 100.0 - 100.0 / (1.0 + avg_gain / avg_loss)
    return out


def atr(
    highs: Sequence[float],
    lows: Sequence[float],
    closes: Sequence[float],
    period: int = 14,
) -> np.ndarray:
    """Average True Range (Wilder). NaN for the first ``period`` samples.

    Matches ``indicators.ts::atr``: TR[0] = high-low, TR[i] = max of the three
    true-range terms; the ATR seed is the mean of TR[1..period].
    """
    n = len(closes)
    out = np.full(n, np.nan, dtype=float)
    if n <= period or period <= 0:
        return out

    tr = np.zeros(n, dtype=float)
    tr[0] = float(highs[0]) - float(lows[0])
    for i in range(1, n):
        tr[i] = max(
            float(highs[i]) - float(lows[i]),
            abs(float(highs[i]) - float(closes[i - 1])),
            abs(float(lows[i]) - float(closes[i - 1])),
        )

    s = 0.0
    for i in range(1, period + 1):
        s += tr[i]
    prev = s / period
    out[period] = prev
    for i in range(period + 1, n):
        prev = (prev * (period - 1) + tr[i]) / period
        out[i] = prev
    return out


def macd(
    values: Sequence[float],
    fast: int = 12,
    slow: int = 26,
    signal_period: int = 9,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """MACD line, signal line, histogram.

    The signal EMA is computed only over the portion where the MACD line is
    defined (sliced from the first valid index), matching ``indicators.ts::macd``.
    Returns ``(macd_line, signal, hist)``.
    """
    n = len(values)
    fast_ema = ema(values, fast)
    slow_ema = ema(values, slow)

    macd_line = np.full(n, np.nan, dtype=float)
    for i in range(n):
        if not (math.isnan(fast_ema[i]) or math.isnan(slow_ema[i])):
            macd_line[i] = fast_ema[i] - slow_ema[i]

    signal = np.full(n, np.nan, dtype=float)
    first_valid = -1
    for i in range(n):
        if not math.isnan(macd_line[i]):
            first_valid = i
            break
    if first_valid >= 0:
        sliced = macd_line[first_valid:]
        sig = ema(sliced, signal_period)
        for i in range(len(sig)):
            signal[first_valid + i] = sig[i]

    hist = np.full(n, np.nan, dtype=float)
    for i in range(n):
        if not (math.isnan(macd_line[i]) or math.isnan(signal[i])):
            hist[i] = macd_line[i] - signal[i]
    return macd_line, signal, hist


def slope(values: Sequence[float], lookback: int = 3) -> np.ndarray:
    """Raw difference ``values[i] - values[i - lookback]`` with NaN warmup.

    Matches ``indicators.ts::slope``.
    """
    n = len(values)
    out = np.full(n, np.nan, dtype=float)
    for i in range(lookback, n):
        vi = float(values[i])
        vp = float(values[i - lookback])
        if math.isnan(vi) or math.isnan(vp):
            continue
        out[i] = vi - vp
    return out
