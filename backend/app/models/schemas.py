"""Pydantic v2 models for request/response shapes.

These mirror the TypeScript interfaces in ``frontend/src/lib/types.ts`` so the
frontend can consume identical JSON. Float fields that may legitimately be
non-finite on the wire (NaN/Infinity) are declared ``Optional[float]`` and the
:func:`sanitize` helper converts them to ``None`` before serialization — this
matches JavaScript's ``JSON.stringify`` which emits ``null`` for ``NaN`` and
``Infinity`` (the frontend uses ``Number.isNaN`` / null checks).
"""
from __future__ import annotations

import math
from typing import Optional

from pydantic import BaseModel, ConfigDict


def sanitize(obj):
    """Recursively convert NaN / Infinity floats to ``None``.

    FastAPI/Starlette's JSON encoder rejects non-finite floats, and the
    frontend expects ``null`` for those (same as ``JSON.stringify`` in JS).
    """
    if isinstance(obj, float):
        if math.isnan(obj) or math.isinf(obj):
            return None
        return obj
    if isinstance(obj, dict):
        return {k: sanitize(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [sanitize(v) for v in obj]
    return obj


class Kline(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    time: float  # unix seconds (Binance open time / 1000)
    open: float
    high: float
    low: float
    close: float
    volume: float


class Ticker24h(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    symbol: str
    lastPrice: str
    priceChangePercent: str
    highPrice: str
    lowPrice: str
    volume: str
    quoteVolume: str


class Depth(BaseModel):
    bids: list[list[str]]
    asks: list[list[str]]


class Signal(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    time: float
    symbol: str
    direction: str  # "BUY" | "SELL" | "FLAT"
    entry: float
    stop: float
    target: float
    confidence: float
    atr: float
    rsi: float
    emaFast: float
    emaSlow: float


class Snapshot(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    emaFast: Optional[float] = None
    emaSlow: Optional[float] = None
    trend: str  # "UP" | "DOWN" | "FLAT"
    rsi: Optional[float] = None
    atr: Optional[float] = None
    macdHist: Optional[float] = None
    price: float


class BacktestTrade(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    signal: Signal
    status: str  # "OPEN" | "TARGET" | "STOP" | "TIMEOUT"
    exitTime: float  # = signal.time if still OPEN
    exitPrice: float  # = current price if still OPEN
    outcome: str  # "target" | "stop" | "timeout"
    pnlPct: float  # percent of entry, signed; 0 for OPEN
    rMultiple: float  # realized R:R; 0 for OPEN


class EquityPoint(BaseModel):
    time: float
    equity: float


class BacktestResult(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    trades: list[BacktestTrade]
    wins: int
    losses: int
    winRate: float
    totalReturnPct: float
    sharpe: float
    maxDrawdownPct: float
    equity: list[EquityPoint]


class RBucket(BaseModel):
    bucket: str
    count: int


class ConfidenceBand(BaseModel):
    band: str
    trades: int
    winRate: float
    avgR: float


class PerSymbolSummary(BaseModel):
    symbol: str
    trades: int
    winRate: float
    totalR: float
    avgR: float


class OutcomeCounts(BaseModel):
    OPEN: int
    TARGET: int
    STOP: int
    TIMEOUT: int


class StrategySummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    trades: int
    open: int
    closed: int
    wins: int
    losses: int
    timeouts: int
    winRate: float  # over decided (TARGET + STOP) only
    winRateAll: float  # over all closed trades incl timeout
    profitFactor: Optional[float] = None  # Infinity -> null
    expectancyR: float
    avgWinR: float
    avgLossR: float
    avgTradeR: float
    bestTradeR: float
    worstTradeR: float
    maxWinStreak: int
    maxLossStreak: int
    outcomeCounts: OutcomeCounts
    rBuckets: list[RBucket]
    confidenceBands: list[ConfidenceBand]
    perSymbol: list[PerSymbolSummary]
